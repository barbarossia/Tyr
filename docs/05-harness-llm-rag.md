# 05 — Harness, LLM and RAG

The harness (Python 3.13, FastAPI) is the agent. It owns turn execution, skill routing, context
assembly, retrieval, model calls, checkpoints, and — critically — **every write to conversation
state and preferences**. The API never decides what the agent does next.

Research basis for this document is listed in §13. The design borrows *separation
principles* from three internal study series, not their machinery: the harness here is small and
synchronous per turn, so checkpoint state and replayable transcript are two Postgres tables, not
a serialized SDK run object.

## 1. Process shape

```
harness/
├── app/
│   ├── main.py            # FastAPI app, startup validation, health
│   ├── api/internal.py    # /internal/v1/* routes (pydantic models at the edge)
│   ├── turn/
│   │   ├── orchestrator.py# one turn: reserve → assemble → retrieve → generate → validate → commit
│   │   ├── context.py     # context assembly
│   │   └── commit.py      # single transaction
│   ├── skills/
│   │   ├── registry.py    # load + validate manifests at startup, lookup by id@version
│   │   └── router.py      # choose skill for a turn
│   ├── workflows/
│   │   ├── engine.py      # step/branch executor
│   │   └── definitions/   # product-finder@1.0.0.yaml, store-policy@1.0.0.yaml, saved-preferences@1.0.0.yaml
│   ├── retrieval/
│   │   ├── filters.py     # SQL eligibility (the only place constraints are applied)
│   │   ├── rank.py        # vector ranking over the eligible set
│   │   └── citations.py   # post-generation citation validation
│   ├── memory/
│   │   ├── store.py       # MemoryStore protocol
│   │   ├── postgres.py    # deployed adapter
│   │   └── in_memory.py   # deterministic test adapter
│   ├── providers/
│   │   ├── chat.py        # ChatProvider protocol + hosted + deterministic
│   │   └── embeddings.py  # EmbeddingProvider protocol + hosted + deterministic
│   └── db/                # asyncpg pool, queries, migrations runner
├── skills/                # packaged manifests (also served by discovery)
└── tests/
```

This is deliberately a package, not a framework integration. The brief's value is a reviewable
transition table, and a hand-written executor shows the table.

## 2. Skill registry

Manifests are files, deployed through Git, validated at startup. A manifest that fails
validation stops the process — no partial registry.

```yaml
# skills/product-finder.yaml
id: product-finder
version: 1.0.0
name: Product finder
description: Finds pet products that match species, product type, and budget, with cited prices.
when:
  any_of:
    - intent in [find_product, refine_product]
    - state.pending_question is not null
inputs:
  - name: species
    type: enum
    values: [cat, dog, bird, fish, small-pet]
    required: true
    question: "Which pet is this for?"
  - name: category
    type: enum
    values: [toy, food, bed, litter, grooming, travel]
    required: true
    question: "What kind of product are you looking for?"
  - name: budgetMaxCents
    type: integer
    minimum: 100
    maximum: 50000
    required: true
    question: "Do you have a budget in mind?"
  - name: budgetInclusive
    type: boolean
    required: false
    default: false
    # set by normalize_constraints from the shopper's wording:
    # "under $20" -> false; "up to $30" / "budget of $30" -> true
tools:
  - catalog.search
  - policy.search
workflow: product-finder@1.0.0
output_contract: ProductRecommendationSet
```

Startup validation checks: unique `id@version`; `workflow` resolves; every step's tool is in the
manifest's `tools`; every `inputs` entry is either collected by a step or answered by a
`question`; `output_contract` exists in the contract registry; input names do not collide with
reserved fields (`state`, `pending_question`).

Discovery (`GET /api/v1/skills`, projected by the API) exposes `id`, `name`, `description`,
`version` only. Inputs and tool lists stay internal — the brief asks for names and
descriptions.

**Borrowed from H06** (`01-Projects/AI-Agent/apac-harness-快速上手/H06-会话技能与产物存储.md`):
that note separates *history*, *skill metadata*, *skill files*, and *generated artifacts*, and
insists conversation history has exactly one owner. Tyr keeps the same discipline:

| Data | Owner | Storage | Not allowed |
| --- | --- | --- | --- |
| Transcript | harness `turns` table | Postgres | API or UI writing turns |
| Skill metadata | registry files (Git) | packaged manifests | DB rows edited at runtime |
| Workflow definitions | registry files (Git) | YAML | version bump without manifest bump |
| Retrieved evidence | `retrieval_events` | Postgres | regeneration-time "recall" of old passages |

Tyr has no artifact/sandbox layer; H06's fourth class (generated files) has no counterpart and
is explicitly out of scope.

## 3. Workflow model

Three levels, mirroring the composition in `G03` (`gen-ai-platform-快速上手/G03-RAG的TaskChainPlan.md`),
reduced to what a bounded turn needs:

```mermaid
flowchart LR
  S["Skill<br/>(when + inputs + tools)"] --> W["Workflow<br/>(ordered steps + branches)"]
  W --> T["Step<br/>(deterministic | model | tool)"]
  T --> B{"branch on<br/>upstream output"}
  B -->|missing input| Q["ask + checkpoint"]
  B -->|complete| A["answer + checkpoint"]
```

- **Step** — the minimum executable unit. Kinds: `derive` (pure function over fields),
  `tool` (catalog/policy/memory call, validated against the manifest), `model` (structured output
  against a declared contract), `validate` (assertion; failure routes to a branch, never throws to
  the caller).
- **Branch** — a condition over the *upstream step's output*, following G03's rule that a branch
  is decided only from the previous step's result, evaluated in declaration order, first match
  wins. No branch may read arbitrary session state.
- **Workflow** — ordered steps plus explicit `on_missing` and `on_empty` transitions. Every
  workflow ends in exactly one terminal step: `answer`, `ask`, or `fallback`.

```yaml
# workflows/definitions/product-finder@1.0.0.yaml
id: product-finder
version: 1.0.0
steps:
  - id: extract
    kind: model
    contract: ConstraintExtraction
    prompt: prompts/product-finder/extract.md
    merge: replace_non_null      # new turn values override checkpointed values

  - id: normalize
    kind: derive
    run: normalize_constraints   # trims, lowercases enums, applies saved defaults
    on_invalid: { goto: ask_missing }

  - id: ask_missing
    kind: validate
    require: [species, category]
    on_fail: { goto: respond_ask }

  - id: eligible
    kind: tool
    tool: catalog.search
    args: { species: "$species", category: "$category",
            maxPriceCents: "$budgetMaxCents", maxPriceMode: "$budgetMode" }
    on_empty: { goto: respond_no_match }

  - id: evidence
    kind: tool
    tool: policy.search
    args: { query: "$policy_query" }

  - id: compose
    kind: model
    contract: ProductRecommendationSet
    prompt: prompts/product-finder/compose.md
    evidence: [eligible, evidence]

  - id: validate_citations
    kind: validate
    run: citations_subset_of_evidence
    on_fail: { goto: respond_without_claims }

  - id: respond_answer
    kind: terminal
    emit: answer

  - id: respond_ask
    kind: terminal
    emit: ask
    question: "$first_missing.question"

  - id: respond_no_match
    kind: terminal
    emit: ask
    question: "Nothing matches that. Which would you change: budget, product type, or pet?"

  - id: respond_without_claims
    kind: terminal
    emit: fallback
    reason: no_evidence
```

`emit: ask` with a `question` is what the checkpoint stores as `pendingQuestion`. `emit: answer`
clears it.

**Borrowed from G03:** steps pass outputs by name, and a conditional branch reads only the
upstream output (`upstream_output`) rather than global state — that single rule is what makes
the transition table reviewable. G03's `stream` variant (progress queue, background thread) is
**not** adopted; Tyr returns one result per turn (see [02 §6](02-architecture.md#6-decisions-and-rejected-alternatives)).
The harness does keep G03's distinction between `final` (value) and progress (observability):
the turn returns a value, while progress is emitted as structured log events, not as a second
transport.

## 4. Mid-workflow skill switch

Walkthrough step 2 mixes a policy question into a shopping turn. Routing is explicit, not
"the model decides":

1. If `pending_question` exists and the new message is a plausible answer to it, continue the
   active skill.
2. Else if the message matches `store-policy.when` (policy intent), run `store-policy` with the
   active checkpoint attached as context, answer, then restore the *same* checkpoint — the
   pending shopping question is re-asked in the same response as a follow-up line.
3. Else re-route from the start; the previous checkpoint is kept as `superseded` so a stale
   answer cannot be resumed later.

The policy answer is emitted as `assistant.followUp = { kind: "suggest", text: "Back to your
toy: do you have a budget?" }` so the reviewer sees the workflow was not lost. The resume
itself is a database read of the checkpoint, not in-process state — which is why step 4
(reload) works.

## 5. Retrieval and ranking

Two corpora, one rule: **constraints first, similarity second**.

### 5.1 Catalog

```sql
-- Step 1: eligibility (all constraints, no vectors). Comparator is explicit.
-- $3 = budget in cents (NULL = no budget), $4 = inclusive (true for "up to $30").
WITH eligible AS (
  SELECT p.product_id, p.name, p.price_cents, p.in_stock, p.summary
  FROM tyr.products p
  WHERE p.species @> ARRAY[$1]::text[]          -- 'cat'
    AND p.category = $2                          -- 'toy'
    AND p.price_cents < COALESCE($3, 2147483647) + CASE WHEN $4 THEN 1 ELSE 0 END
    AND ($5::boolean IS NOT TRUE OR p.in_stock)
)
SELECT e.product_id, e.name, e.price_cents, e.in_stock, e.summary,
       pe.embedding <=> $6::vector AS distance
FROM eligible e
JOIN tyr.product_embeddings pe
  ON pe.product_id = e.product_id AND pe.model_id = $7
ORDER BY pe.embedding <=> $6::vector
LIMIT $8;
```

The comparator is stored, not inferred at render time: "Under $20" yields
`budgetMaxCents = 2000, budgetInclusive = false` and `price_cents < 2000`; "up to $30" yields
`3000, true` and `price_cents < 3001` (equivalent to `<= 3000` for integer cents). The
`+ CASE` form keeps one predicate for both modes and makes the boundary testable as a single
SQL string. `normalize_constraints` derives the tool argument `budgetMode` (`lt` / `lte`) from
`budgetInclusive`, so the workflow passes a value the tool validates rather than a boolean it
has to reinterpret.

- The `eligible` CTE is materialized at demo scale (≤ 500 rows), so the ranking step is an exact
  distance sort over a small set. No approximate recall can drop an eligible product — that is the
  point of "eligibility before ranking".
- **This is not free by accident.** pgvector applies a `WHERE` filter *after* an approximate index
  scan, so an HNSW plan for this statement could return fewer than `LIMIT` rows (at 10%
  selectivity and `ef_search = 40`, roughly four rows survive). The ranking query therefore runs
  with `SET LOCAL enable_indexscan = off` inside its own read-only transaction, forcing the exact
  scan the eligible set is sized for. A test asserts the returned row count equals the eligible
  count when `LIMIT ≥ eligible count`.
- If the eligible set ever reaches the escalation threshold, the query flips to the index and must
  add `SET LOCAL hnsw.iterative_scan = strict_order` plus `hnsw.max_scan_tuples`; the setting is
  chosen in one function, not sprinkled through call sites. Thresholds and the rationale are in
  [06 §4](06-data-cache.md#4-vector-index-policy).
- `distance` is used for ordering only; it is not shown to the shopper and not sent to the model
  as a score. The model receives names, prices, stock, and summaries.

### 5.2 Policy corpus

`policy.search` filters by `doc_id`/`audience` metadata first (e.g. `topic = returns`), then
ranks passages by `<=>` with `hnsw.ef_search = 64`. Top 3 passages, each ≥ 0.35 cosine
similarity; below threshold the step returns empty and the workflow takes `on_empty`.

### 5.3 Query construction

The embedding query is assembled deterministically, never by the model:

```
{normalized shopper message}
species=cat; category=toy; budget<2000; stock=in
```

This makes the same message produce the same query vector, and makes a retrieval regression
reproducible from the transcript.

### 5.4 What reaches the model

Exactly the retrieved rows and passages, formatted as a numbered evidence block:

```
[P1] Feather Pounce Mouse — $12.50 — in stock — cat toy. Soft feather wand...
[P2] Crinkle Tunnel — $18.00 — in stock — cat toy. Collapsible tunnel...
[D1] Returns (policy) — "Unused items may be returned within 60 days of delivery."
```

The model is instructed to answer only from these IDs and to cite them. Prices in prose are
ignored by the UI (see [03 §5](03-frontend.md#5-assistant-rendering-rules)); the renderer uses
row values.

**Borrowed from G04** (`gen-ai-platform-快速上手/G04-从API追到RAG流式执行.md`): that trace
demonstrates a clean split between HTTP validation, execution, and output transport, with the
request identity carried down (`x-request-id`) and errors as first-class outcomes. Tyr adopts
the split (pydantic at the edge, pure execution below, one output shape) and the identity
propagation; it does not adopt the SDK's dual streaming paths, because the turn is bounded.

## 6. Context assembly and memory

`W12` (`24周学习计划/Week-12-Memory-RAG-State.md`) separates five kinds of information by
lifecycle. Tyr uses that split as a budget table:

| Class | Tyr object | Lifetime | In prompt? |
| --- | --- | --- | --- |
| Conversation history | `turns` rows for this session | Session | Last 6 messages, ≤ 2,000 tokens total |
| Short-term working state | in-request `TurnContext` | One request | Yes (implicit) |
| Long-term memory | `preferences` via `MemoryStore` | Visitor | Only keys relevant to the active skill |
| RAG evidence | this turn's `retrieval_events` | One request | Yes, numbered evidence block |
| Agent state | `checkpoints` row | Session (pinned to workflow version) | As structured fields, not prose |

This is why a 100-turn session still costs one bounded prompt, and why "history" is never the
memory mechanism. W12's rule — do not keep stuffing all history into context — is enforced by
the token budget constant, not by good intentions.

### MemoryStore

```python
from typing import Protocol, Literal

PreferenceKey = Literal["preferredSpecies", "preferredCategory", "preferredBudgetCents"]
PreferenceValue = str | int

class MemoryStore(Protocol):
    async def read(self, visitor_id: str, keys: list[PreferenceKey] | None = None) -> dict[PreferenceKey, PreferenceValue]: ...
    async def upsert(self, visitor_id: str, key: PreferenceKey, value: PreferenceValue) -> None: ...
    async def delete(self, visitor_id: str, key: PreferenceKey) -> None: ...
```

- Only `preferred*` keys are accepted; anything else is `unsupported_preference` (400 at the API,
  rejected again in the harness).
- Values are validated: `preferredSpecies` ∈ species enum, `preferredBudgetCents` ∈ 100..50000.
- **Explicit only.** The extractor may *detect* "remember that I shop for a cat", but writing
  happens through the `saved-preferences` skill's `memory.upsert` step and only when the message
  contains an explicit save intent. Nothing else writes memory.
- **Precedence:** current-turn instruction > checkpointed field > saved preference. Applying a
  saved value sets `fields.speciesFromPreference = true`, which the answer renderer uses for the
  "Using your saved preference" badge.

**Borrowed from G05** (`gen-ai-platform-快速上手/G05-ADK与AgentBuilder.md`): session service and
semantic memory service are separate objects with separate lifetimes and separate storage; and
recovery capability is a property of the store, not of a class name. Tyr mirrors that by making
memory an interface with two adapters, and by making resume depend on a stored, validated
checkpoint rather than on "the process still has state".

The in-memory adapter exists so the deterministic test profile can prove retrieval, checkpoint,
and citation rules without Postgres; the Postgres adapter is what both deployed environments
use.

## 7. Generation and citation validation

Two primary model calls per guided turn (constraint extraction and answer generation), strict
structured output, and at most one repair call total. A greeting, missing-field question, empty
catalog result, or deterministic rule response may finish without answer generation. Unfiltered
catalog browsing does not require the guided workflow's budget question. Hard call ceilings and
the overall deadline are in [the v1 contracts](contracts/v1.md).

```jsonc
// contract ProductRecommendationSet
{
  "answer": "string, ≤ 1,500 chars, must cite [Pn]/[Dn]",
  "citations": ["P1", "D1"],
  "preferencesApplied": ["preferredSpecies"],
  "followUp": { "text": "string", "kind": "clarify|suggest" } // or null
}
```

Validation pipeline, in order (any failure is recoverable, none throws to the client):

1. **Schema** — pydantic parse. Invalid → one repair retry with the validation error appended;
   still invalid → `fallback: no_evidence` with a safe message and a `model.output_invalid` log.
2. **Citation subset** — every returned citation ID must exist in this turn's evidence set.
   Unknown IDs are dropped and counted (`citation.dropped`).
3. **Claim guard** — if the answer asserts a policy fact (regex on modal policy phrases) and no
   policy citation survived, replace with the fallback sentence. This is what prevents an
   uncited return-policy claim.
4. **Price guard** — extract `$n.nn` from the answer, compare to cited product rows; on mismatch
   log `answer.price_mismatch` and render from rows (UI rule).
5. **Empty result** — if `eligible` was empty, the workflow already routed to `respond_no_match`
   and the model is not called at all.

The final assistant `text`, `citations`, and `products` are stored on the turn row, so a reload
renders exactly what the reviewer saw.

## 8. Turn consistency

The transaction boundary in one place:

```python
async def handle_turn(req: TurnRequest) -> TurnResult:
    async with pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            session = await repo.read_session(conn, req.session_id, req.visitor_id)
            if session is None:
                raise NotFound("session_not_found")
            prior = await repo.find_turn(conn, req.session_id, req.turn_id)
            if prior:
                if prior.request_hash != hash(req.message):
                    raise Conflict("turn_id_reused")
                return prior.result(replayed=True)          # same body, no new work
            if session.revision != req.expected_revision:
                raise Conflict("stale_revision", current_revision=session.revision)
            checkpoint = await repo.load_checkpoint(conn, session)
            context = await repo.load_context(conn, session, checkpoint)
    # Release the snapshot connection before retrieval and provider work.

    # model calls and retrieval happen outside any transaction
    result, evidence = await execute_turn(...)

    async with pool.acquire() as conn:
      async with conn.transaction():
        recheck = await repo.lock_session(conn, req.session_id, req.visitor_id)
        # Recheck ownership, active status, duplicate ID, and revision under the lock.
        prior = await repo.find_turn(conn, req.session_id, req.turn_id)
        if prior:
            if prior.request_hash != hash(req.message):
                raise Conflict("turn_id_reused")
            return prior.result(replayed=True)
        if recheck.revision != req.expected_revision:
            raise Conflict("stale_revision", current_revision=recheck.revision)
        await repo.insert_turn(conn, ..., request_id=req.request_id)
        await repo.upsert_checkpoint(conn, ..., workflow_version=pinned_version)
        await repo.insert_retrieval_events(conn, ..., evidence_ids=[...])
        await repo.bump_revision(conn, req.session_id)
    return result
```

Rules:

- The provider is never called while a row lock or read connection is held. A slow provider
  must not block another tab or exhaust the connection pool.
- A policy interruption answers from policy evidence, then returns the pending shopping
  question with the existing checkpoint unchanged.
- Guided recommendations collect a budget before catalog retrieval. Unfiltered catalog browse
  remains available without a budget.
- `turn_id` is the durable idempotency key, scoped to the session. It is the direct application
  of `W14`'s idempotency lesson: the durable effect (the model call, the retrieval) can happen
  before the state update, so the state update must be replay-safe.
- Checkpoints pin `workflow_version`. On load, if the registry no longer has that exact version,
  the harness does **not** resume into a newer definition; it archives the checkpoint, starts the
  skill from step 1 with the collected fields as hints, and logs `checkpoint.version_missing`.
  This is H05's "validate runtime identity before resuming" rule adapted to a versioned registry.

## 9. Deterministic profile

`MODEL_PROVIDER=deterministic` swaps both providers; nothing else changes.

| Component | Hosted | Deterministic |
| --- | --- | --- |
| Chat | Provider API, structured output | Fixture map keyed by `(skill, state, sha256(system+evidence+message))`; miss → assertion error in tests, safe fallback in dev |
| Embeddings | `text-embedding-3-small`, 1536 dims | Signed n-gram hashing into 1536 dims, L2-normalised, seeded by `EMBEDDING_SEED` |
| Retrieval | pgvector over seeded vectors | Same tables, seeded with deterministic vectors at seed time |
| Persistence | Postgres | Postgres (tests may use the in-memory `MemoryStore`) |

The deterministic embedder is intentionally lexical: it makes "cat toy under $20" rank actual cat
toys above other rows, exercises the same SQL and the same cosine path, and needs no network.
`tests/retrieval/test_ranking.py` asserts that changing only the budget flips the eligible set and
never changes the order of rows that stay eligible.

## 10. Error taxonomy (harness → API)

| Harness outcome | API mapping | Client effect |
| --- | --- | --- |
| `session_not_found` | 404 | New session |
| `stale_revision` | 409 + `currentRevision` | Refetch, resend |
| `turn_id_reused` | 409 | New `turnId` |
| `provider_unavailable` | 503 | Retry same turn |
| `model_output_invalid` | 200 with `fallback: no_evidence` | Shows fallback text; logged for tests |
| `checkpoint.version_missing` | 200 (workflow restarted) | Questions re-asked from saved fields |
| unhandled | 500 + `requestId` | Bug |

## 11. Observability hooks

Structured events (§4 of [02](02-architecture.md#4-request-identity-and-tracing)) plus these
turn-scoped fields: `skill`, `workflowVersion`, `stepsExecuted`, `retrievalCount`,
`citationCount`, `citationDropped`, `modelLatencyMs`, `repairAttempts`, `replayed`.
These make the acceptance criteria measurable without reading prompts.

## 12. Tests that must exist

- Registry validation: duplicate `id@version`, dangling workflow ref, tool not declared, missing
  question for a required input — each fails startup with a specific error.
- Step/branch: missing species → `respond_ask`; missing category → `respond_ask`; budget change
  reuses collected fields; policy turn restores pending question.
- Retrieval: `$20` boundary is inclusive; `$19.99` excludes the $20 item; out-of-stock excluded;
  eligibility never depends on vector distance.
- Citations: fabricated ID dropped; policy claim with no policy citation → fallback; empty policy
  result → `no_evidence`.
- Consistency: duplicate `turnId` returns stored result (one row); stale revision 409; concurrent
  turns with the same revision → exactly one success.
- Memory: explicit save writes; read in a second session; clear removes; other visitor sees none.

## 13. Design references

| Source | What was taken | What was deliberately not taken |
| --- | --- | --- |
| `01-Projects/AI-Agent/apac-harness-快速上手/H05-流式事件与暂停恢复.md` | Separate *replayable events* (client-visible) from *execution state* (checkpoint); validate runtime/version identity before resume; disconnect ≠ cancel | Serialized SDK `RunState` objects, SSE event replay, interaction approval machinery — Tyr's turn is bounded and synchronous |
| `01-Projects/AI-Agent/apac-harness-快速上手/H06-会话技能与产物存储.md` | One owner per data class; skill metadata and skill files are not conversation state; nothing duplicates history | Workspace materialization, artifact collection, S3 session workspaces — no sandbox in Tyr |
| `01-Projects/AI-Agent/gen-ai-platform-快速上手/G03-RAG的TaskChainPlan.md` | Step → workflow composition; branch conditions read only the upstream output; `final` value vs progress output are different things | Framework `Plan`/`Chain` classes, thread-pool streaming, dynamic chain construction |
| `01-Projects/AI-Agent/gen-ai-platform-快速上手/G04-从API追到RAG流式执行.md` | HTTP validation at the edge, execution below, one output shape, request identity carried through | Dual streaming paths, managed stream capacity handling |
| `01-Projects/AI-Agent/gen-ai-platform-快速上手/G05-ADK与AgentBuilder.md` | Session vs long-term memory as separate objects with separate lifetimes; recoverability is a property of the store | Google ADK wrappers, backup/`pop_events` replay, external memory backends |
| `01-Projects/AI-Agent/24周学习计划/Week-12-Memory-RAG-State.md` | Five-class lifecycle model (history, short-term, long-term, RAG, state) and the budget table derived from it | Treating history as memory |
| `01-Projects/AI-Agent/24周学习计划/Week-14-Persistence-Checkpoint.md` | Checkpoint at step boundaries; durable idempotency key; a committed side effect can precede the state update | Graph checkpointer, super-step semantics |

Each reference is a study note about a different codebase. The notes themselves warn against
transplanting mechanisms across runtimes (H05's `RunState` ≠ ADK recovery); this plan therefore
takes the documented *boundaries* only.
