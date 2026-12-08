import hashlib
import json
import logging
import re

from app.db import store
from app.models import Constraints, TurnRequest
from app.providers import EXPLICIT_SAVE

logger = logging.getLogger("tyr")
NO_EVIDENCE = "The demo knowledge base doesn't cover that. I can help with pet products, services, shipping, and returns."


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
    policy_claim = re.search(
        r"\b(return|refund|shipping|delivery|warranty)\b", generation.answer, re.I
    )
    if policy_claim and not any(available[c]["kind"] == "policy" for c in cited):
        return NO_EVIDENCE, [], "no_evidence"
    allowed_prices = set(
        re.findall(r"\$\d+(?:\.\d{1,2})?", " ".join(available[c]["excerpt"] for c in cited))
    )
    if any(
        price not in allowed_prices
        for price in re.findall(r"\$\d+(?:\.\d{1,2})?", generation.answer)
    ):
        return (
            "See the matching options and their current prices on the cards below.",
            [available[c] for c in cited],
            None,
        )
    return generation.answer, [available[c] for c in cited], None


class TurnService:
    def __init__(self, pool, providers, registry, memory):
        self.pool, self.providers, self.registry, self.memory = pool, providers, registry, memory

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
        history = [
            {"role": m["role"], "content": m["text"][:900]} for m in current["messages"][-6:]
        ]
        extraction = await self.providers.extract(req.message, work["fields"], history)
        changes = extraction.model_dump(exclude_none=True)
        for name in ("species", "category", "budget_max_cents", "budget_inclusive", "kind"):
            if name in changes:
                setattr(fields, name, changes[name])
        if extraction.species:
            fields.species_from_preference = False
        prefs = {p["key"]: p["value"] for p in current["preferences"]}
        applied = []
        for key, name in {
            "preferredSpecies": "species",
            "preferredCategory": "category",
            "preferredBudgetCents": "budget_max_cents",
        }.items():
            if getattr(fields, name) is None and key in prefs:
                setattr(fields, name, prefs[key])
                if name == "species":
                    fields.species_from_preference = True
                applied.append(key)
        fields = Constraints.model_validate(fields.model_dump())
        if fields.species_from_preference and "preferredSpecies" not in applied:
            applied.append("preferredSpecies")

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
        evidence, products, updates = [], [], {}
        answer, fallback, follow_up = "", None, None

        async def collect():
            nonlocal answer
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
            embedding = await self.providers.embed(query)
            async with self.pool.acquire() as conn:
                products = await store.ranked_products(
                    conn, fields, embedding, self.providers.settings.model_id
                )
            evidence.extend(product_citation(p) for p in products)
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
                embedding = await self.providers.embed(query)
                async with self.pool.acquire() as conn:
                    evidence.extend(
                        await store.policy_evidence(
                            conn,
                            extraction.policy_topic,
                            embedding,
                            self.providers.settings.model_id,
                        )
                    )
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
            if EXPLICIT_SAVE.search(req.message):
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
                generated = await self.providers.generate(req.message, evidence, history)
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
                    ids = [e["id"] for e in evidence if e["kind"] == kind]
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
