import asyncio
import hashlib
import json
import logging
import re

from app.db import store
from app.models import Constraints, TurnRequest
from app.providers import TurnBudget, classify_memory_intent, has_affirmative_save_consent

logger = logging.getLogger("tyr")
NO_EVIDENCE = "The demo knowledge base doesn't cover that. I can help with pet products, services, shipping, and returns."
SAFE_POLICY_PHRASES = (
    "is not veterinary care",
    "consult your veterinarian",
    "ask your veterinarian",
    "does not create an appointment",
    "does not accept real bookings",
    "does not process refunds",
    "no real booking is made",
)
UNSUPPORTED_CLAIM_RE = re.compile(
    r"\b(?:"
    r"cures?|cured|curing|heals?|healing|diagnos\w*|prescrib\w*|"
    r"treat(?:s|ed|ing)?\s+(?:\w+\s+){0,2}(?:disease|illness|infection|condition|kidney|cancer|diabetes)|"
    r"kidney\s+disease|medical\s+advice|veterinary\s+care|"
    r"guarante\w*|warrant\w*|insur\w*|fda\s+approved|legal\s+advice|"
    r"appointment\s+(?:is\s+)?(?:booked|confirmed|scheduled)|"
    r"order\s+(?:is\s+)?(?:placed|confirmed)|payment\s+processed"
    r")\b",
    re.I,
)
POLICY_DURATION_RE = re.compile(
    r"\b\d+\s*(?:business\s+)?(?:days?|weeks?|months?|years?|hours?)\b", re.I
)


def event(name, request_id, **fields):
    logger.info(
        json.dumps({"service": "harness", "event": name, "requestId": str(request_id), **fields})
    )


def replay(prior, request_hash):
    if prior["request_hash"] != request_hash:
        raise store.Problem(409, "turn_id_reused")
    return {**prior["result"], "replayed": True}


def product_citation(product):
    return {
        "id": product["productId"],
        "kind": "product",
        "title": product["name"],
        "excerpt": f"${product['priceCents'] / 100:.2f} · {product['kind']} · {product['summary']}",
        "url": None,
    }


def validate_generation(generation, evidence):
    available = {e["id"]: e for e in evidence}
    cited = list(dict.fromkeys(c for c in generation.citations if c in available))
    # Never retain factual prose when its accompanying evidence is absent or fabricated.
    if not cited or any(c not in available for c in generation.citations):
        return NO_EVIDENCE, [], "no_evidence"

    cited_evidence = [available[c] for c in cited]
    cited_text = " ".join(
        f"{item.get('title', '')} {item.get('excerpt', '')}" for item in cited_evidence
    )
    sanitized_answer = generation.answer.lower()
    for phrase in SAFE_POLICY_PHRASES:
        sanitized_answer = sanitized_answer.replace(phrase, " ")

    if UNSUPPORTED_CLAIM_RE.search(sanitized_answer):
        return NO_EVIDENCE, [], "no_evidence"

    policy_claim = re.search(
        r"\b(return|refund|shipping|delivery|warranty)\b", generation.answer, re.I
    )
    has_policy_citation = any(item["kind"] == "policy" for item in cited_evidence)
    if policy_claim and not has_policy_citation:
        return NO_EVIDENCE, [], "no_evidence"

    if has_policy_citation:
        cited_lower = cited_text.lower()
        for match in POLICY_DURATION_RE.finditer(generation.answer):
            normalized_duration = " ".join(match.group(0).lower().split())
            if normalized_duration not in " ".join(cited_lower.split()):
                return NO_EVIDENCE, [], "no_evidence"

    allowed_prices = set(
        re.findall(r"\$\d+(?:\.\d{1,2})?", " ".join(item["excerpt"] for item in cited_evidence))
    )
    answer_prices = re.findall(r"\$\d+(?:\.\d{1,2})?", generation.answer)
    if any(price not in allowed_prices for price in answer_prices):
        if has_policy_citation and not any(item["kind"] == "product" for item in cited_evidence):
            return NO_EVIDENCE, [], "no_evidence"
        return (
            "See the matching options and their current prices on the cards below.",
            cited_evidence,
            None,
        )
    return generation.answer, cited_evidence, None


class TurnService:
    def __init__(self, pool, providers, registry, memory, deadline_seconds: float = 20.0):
        self.pool = pool
        self.providers = providers
        self.registry = registry
        self.memory = memory
        self.deadline_seconds = deadline_seconds

    async def handle(self, session_id, req: TurnRequest):
        digest = hashlib.sha256(req.message.encode()).hexdigest()
        # Read a consistent snapshot, then release both transaction and connection before providers.
        async with self.pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                session = await store.require_session(conn, session_id, req.visitor_id)
                prior = await conn.fetchrow(
                    "SELECT request_hash,result FROM tyr.turns WHERE session_id=$1 AND turn_id=$2",
                    session_id,
                    req.turn_id,
                )
                if prior:
                    return replay(prior, digest)
                if session["revision"] != req.expected_revision:
                    raise store.Problem(409, "stale_revision", currentRevision=session["revision"])
                current = await store.snapshot(conn, session_id, req.visitor_id)

        work = current["workflow"]
        if work["skill"]:
            self.registry.get(work["skill"], work["version"])
        fields = Constraints.model_validate(work["fields"])
        prefs = {p["key"]: p["value"] for p in current["preferences"]}

        # Reconcile inherited preference defaults with current saved preferences without
        # altering historical messages or discarding explicit shopper constraints.
        if fields.species_from_preference:
            if "preferredSpecies" in prefs:
                fields.species = prefs["preferredSpecies"]
            else:
                fields.species = None
                fields.species_from_preference = False
        if fields.category_from_preference:
            if "preferredCategory" in prefs:
                fields.category = prefs["preferredCategory"]
            else:
                fields.category = None
                fields.category_from_preference = False
        if fields.budget_from_preference:
            if "preferredBudgetCents" in prefs:
                fields.budget_max_cents = prefs["preferredBudgetCents"]
                fields.budget_inclusive = True
            else:
                fields.budget_max_cents = None
                fields.budget_inclusive = False
                fields.budget_from_preference = False

        history = [
            {"role": m["role"], "content": m["text"][:900]} for m in current["messages"][-6:]
        ]
        budget = TurnBudget(deadline_seconds=self.deadline_seconds)
        memory_intent = classify_memory_intent(req.message)

        evidence: list[dict] = []
        retrieved_evidence: list[dict] = []
        products: list[dict] = []
        updates: dict = {}
        answer, fallback, follow_up = "", None, None
        applied: list[str] = []

        async with asyncio.timeout(budget.remaining_seconds()):
            extraction = await self.providers.extract(
                req.message, work["fields"], history, budget=budget
            )
            if not has_affirmative_save_consent(req.message):
                extraction.save_preference = False

            pure_memory_refusal = (
                memory_intent in ("negated_save", "clear")
                and not extraction.policy_topic
                and not extraction.category
                and extraction.budget_max_cents is None
                and not extraction.kind
            )

            if not pure_memory_refusal:
                changes = extraction.model_dump(exclude_none=True)
                if "species" in changes:
                    fields.species = changes["species"]
                    fields.species_from_preference = False
                if "category" in changes:
                    fields.category = changes["category"]
                    fields.category_from_preference = False
                if "budget_max_cents" in changes:
                    fields.budget_max_cents = changes["budget_max_cents"]
                    fields.budget_inclusive = bool(changes.get("budget_inclusive", False))
                    fields.budget_from_preference = False
                elif "budget_inclusive" in changes and fields.budget_max_cents is not None:
                    fields.budget_inclusive = changes["budget_inclusive"]
                    fields.budget_from_preference = False
                if "kind" in changes:
                    fields.kind = changes["kind"]

            if fields.species is None and "preferredSpecies" in prefs:
                fields.species = prefs["preferredSpecies"]
                fields.species_from_preference = True
            if fields.category is None and "preferredCategory" in prefs:
                fields.category = prefs["preferredCategory"]
                fields.category_from_preference = True
            if fields.budget_max_cents is None and "preferredBudgetCents" in prefs:
                fields.budget_max_cents = prefs["preferredBudgetCents"]
                fields.budget_inclusive = True
                fields.budget_from_preference = True

            fields = Constraints.model_validate(fields.model_dump())

            missing = next(
                (
                    i
                    for i in self.registry.get("product-finder", "1.0.0").inputs
                    if fields.model_dump(by_alias=True).get(i.name) is None
                ),
                None,
            )
            pending = missing.question if missing else None
            state = "collecting" if pending else "answering"
            skill_name = (
                "saved-preferences"
                if extraction.save_preference
                else "store-policy"
                if extraction.policy_topic
                else "product-finder"
            )
            active_skill = self.registry.get(skill_name, "1.0.0")

            if (
                skill_name == "product-finder"
                and not extraction.greeting
                and not pure_memory_refusal
            ):
                for key, is_from_pref in (
                    ("preferredSpecies", fields.species_from_preference),
                    ("preferredCategory", fields.category_from_preference),
                    ("preferredBudgetCents", fields.budget_from_preference),
                ):
                    if is_from_pref and key in prefs:
                        applied.append(key)

            async def collect():
                nonlocal answer
                if pure_memory_refusal:
                    answer = (
                        "I did not save any preferences. You can use the preference controls to manage saved defaults."
                        if memory_intent == "clear"
                        else "Okay, I will not save that preference. Let me know what pet products or services you are looking for."
                    )
                    return False
                if extraction.greeting:
                    answer = "Hello! I'm Tyr. I can help you find pet products and services, compare options, or answer store-policy questions. Which pet are you shopping for?"
                    return False
                if pending:
                    answer = pending
                    return False
                return True

            async def search_catalog():
                nonlocal products, answer, fallback
                query = f"{req.message} species={fields.species}; category={fields.category}; kind={fields.kind}"
                embedding = await self.providers.embed(query, budget=budget)
                async with self.pool.acquire() as conn:
                    products = await store.ranked_products(
                        conn, fields, embedding, self.providers.settings.model_id
                    )
                evidence.extend(product_citation(p) for p in products)
                retrieved_evidence.extend(evidence)
                if not products:
                    answer = "Nothing matches those constraints. Would you like to change the budget, category, or pet?"
                    fallback = "no_eligible_products"
                    return False
                return True

            async def search_policy():
                nonlocal answer, fallback, follow_up
                if extraction.policy_topic != "unsupported":
                    # Topic normalization gives short follow-up questions the same retrieval query.
                    query = f"{extraction.policy_topic} {extraction.policy_topic} policy"
                    embedding = await self.providers.embed(query, budget=budget)
                    async with self.pool.acquire() as conn:
                        policy_rows = await store.policy_evidence(
                            conn,
                            extraction.policy_topic,
                            embedding,
                            self.providers.settings.model_id,
                        )
                        evidence.extend(policy_rows)
                        retrieved_evidence.extend(policy_rows)
                if work["skill"] or extraction.category or extraction.species:
                    follow_up = {
                        "text": pending or "Would you like to see matching options?",
                        "kind": "suggest",
                    }
                if not evidence:
                    answer, fallback = NO_EVIDENCE, "no_evidence"
                    return False
                return True

            async def save_memory():
                nonlocal answer
                if has_affirmative_save_consent(req.message):
                    for name, key in {
                        "species": "preferredSpecies",
                        "category": "preferredCategory",
                        "budget_max_cents": "preferredBudgetCents",
                    }.items():
                        value = getattr(extraction, name)
                        if value is not None:
                            updates[key] = value
                answer = (
                    "Saved your preference for future chats. You can clear it using the preference controls."
                    if updates
                    else "Tell me which pet, category, or budget you want me to remember."
                )
                return True

            async def respond():
                nonlocal answer, evidence, fallback, products
                if evidence:
                    generated = await self.providers.generate(
                        req.message, evidence, history, budget=budget
                    )
                    answer, evidence, fallback = validate_generation(generated, evidence)
                    cited = {e["id"] for e in evidence}
                    products = [p for p in products if p["productId"] in cited]
                return True

            await self.registry.execute(
                active_skill,
                {
                    "collect_fields": collect,
                    "catalog.search": search_catalog,
                    "policy.search": search_policy,
                    "memory.upsert": save_memory,
                    "respond": respond,
                },
            )

        new_work = {
            "skill": "product-finder",
            "version": "1.0.0",
            "state": state,
            "fields": fields.model_dump(by_alias=True),
            "pendingQuestion": pending,
        }
        result = {
            "turnId": str(req.turn_id),
            "sessionRevision": req.expected_revision + 1,
            "replayed": False,
            "assistant": {
                "text": answer,
                "citations": evidence,
                "products": products,
                "followUp": follow_up,
            },
            "workflow": new_work,
            "preferencesApplied": applied,
            "fallback": fallback,
        }
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                session = await store.require_session(conn, session_id, req.visitor_id, lock=True)
                prior = await conn.fetchrow(
                    "SELECT request_hash,result FROM tyr.turns WHERE session_id=$1 AND turn_id=$2",
                    session_id,
                    req.turn_id,
                )
                if prior:
                    return replay(prior, digest)
                if session["revision"] != req.expected_revision:
                    raise store.Problem(409, "stale_revision", currentRevision=session["revision"])
                await conn.execute(
                    "INSERT INTO tyr.turns(session_id,turn_id,seq,user_text,result,request_id,request_hash) VALUES($1,$2,$3,$4,$5,$6,$7)",
                    session_id,
                    req.turn_id,
                    result["sessionRevision"],
                    req.message,
                    result,
                    req.request_id,
                    digest,
                )
                await conn.execute(
                    "UPDATE tyr.sessions SET revision=revision+1,updated_at=now() WHERE session_id=$1",
                    session_id,
                )
                await conn.execute(
                    """INSERT INTO tyr.checkpoints(session_id,skill,workflow_version,state,fields,pending_question)
                    VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(session_id) DO UPDATE SET
                    skill=EXCLUDED.skill,workflow_version=EXCLUDED.workflow_version,state=EXCLUDED.state,
                    fields=EXCLUDED.fields,pending_question=EXCLUDED.pending_question,updated_at=now()""",
                    session_id,
                    new_work["skill"],
                    new_work["version"],
                    state,
                    new_work["fields"],
                    pending,
                )
                for key, value in updates.items():
                    await store.upsert_preference(conn, req.visitor_id, key, value)
                for kind in ("product", "policy"):
                    ids = list(
                        dict.fromkeys(e["id"] for e in retrieved_evidence if e["kind"] == kind)
                    )
                    if ids:
                        await conn.execute(
                            "INSERT INTO tyr.retrieval_events(request_id,session_id,turn_id,kind,filters,evidence_ids) VALUES($1,$2,$3,$4,$5,$6)",
                            req.request_id,
                            session_id,
                            req.turn_id,
                            kind,
                            new_work["fields"],
                            ids,
                        )
        event(
            "turn.committed",
            req.request_id,
            sessionId=str(session_id),
            revision=result["sessionRevision"],
            skill=skill_name,
        )
        return result
