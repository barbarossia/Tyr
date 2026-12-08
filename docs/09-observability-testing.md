# 09 — Observability and Testing

The demo has to be *verifiable by a reviewer in three minutes* and *verifiable by CI in ten*.
That means one request ID, one closed log vocabulary, and one test for every acceptance claim.

## 1. Signals

| Signal | Where | Shape |
| --- | --- | --- |
| Request trace | Worker → API → harness logs | Shared `requestId`, stored on `turns.request_id` and `retrieval_events.request_id` |
| Turn outcome | harness `turn.committed` / `turn.conflict` / `provider.unavailable` | One event per attempt, always with `sessionId`, `revision` |
| Retrieval quality | `retrieval.done` | `retrievalCount`, `eligibleCount`, `minDistance`, `modelId` |
| Citation integrity | `citation.dropped`, `answer.price_mismatch`, `model.output_invalid` | Counted; zero expected in the deterministic suite |
| Memory writes | `memory.upserted`, `memory.cleared` | `visitorId`, `key` — never the value |
| Readiness | `GET /api/readyz` | `{ status, db, harness, schemaVersion, seedChecksum }` |

Deliberately not logged: message text, cookie values, preference values, prompt bodies, harness
token, provider keys. A test greps captured logs for a canary message and fails if it appears.

Metrics are derived from these events rather than a separate metrics pipeline: the demo does not
need a time-series store, and adding one would be untested surface. What the reviewer needs is
*one turn traced end to end*, which the log correlation gives.

## 2. SLOs used as test thresholds

| SLO | Threshold | Measured by |
| --- | --- | --- |
| Turn latency (deterministic) | p95 ≤ 800 ms locally | e2e run, 20 turns |
| Turn latency (hosted, warm) | p95 ≤ 4 s | pre-interview smoke, 10 turns |
| First request after cold start | ≤ 15 s budget, 1–3 s typical | runbook check |
| Citation validity | 100% | contract + e2e assertion |
| Duplicate turn rows | 0 | replay test |
| Cross-visitor leakage | 0 | isolation test |

## 3. Test matrix

A1–A11 refer to the acceptance criteria in [01 §Acceptance traceability](01-overview.md#acceptance-traceability).

| ID | Layer | Test | Asserts | Covers |
| --- | --- | --- | --- | --- |
| T1 | unit | `skills/test_registry.py` | Invalid manifest fails startup with a specific error; duplicate `id@version` rejected | A3 |
| T2 | unit | `workflows/test_branches.py` | Missing species → ask; missing category → ask; branch reads only upstream output | A1, walkthrough 1–2 |
| T3 | unit | `retrieval/test_eligibility.py` | Cap 2000 `exclusive` excludes the $20.00 item and includes $19.99; cap 2000 `inclusive` includes $20.00; out-of-stock excluded | A3 |
| T4 | unit | `retrieval/test_ranking.py` | Ordering is over the eligible set only; changing budget never reorders survivors | A3 |
| T5 | unit | `retrieval/test_citations.py` | Unknown citation dropped; policy claim without policy citation → fallback; empty policy → `no_evidence` | A3 |
| T6 | component | `memory/test_store.py` | Postgres and in-memory adapters satisfy the same protocol tests | A5 |
| T7 | integration | `turn/test_idempotency.py` | Same `turnId` twice → one turn row, second response `replayed: true` | A4 |
| T8 | integration | `turn/test_conflict.py` | Two turns with the same `expectedRevision` → exactly one 200, one 409 with `currentRevision` | A4 |
| T9 | integration | `turn/test_restart.py` | New harness process + same DB → pending question and fields intact | A4 |
| T10 | integration | `turn/test_preference_cross_session.py` | Save in session A, recall in session B, clear, and a second visitor sees nothing | A5 |
| T11 | contract | `api/test_session_ownership.py` | Foreign session and random UUID return identical 404 bodies | A5 |
| T12 | contract | `api/test_openapi_shape.py` | Turn response shape matches the documented contract; `fallback` always present | A3, A4 |
| T13 | contract | `web/test_contracts.ts` | Generated API types compile against the shared component contracts | A1 |
| T14 | component | `assistant/*.spec.ts` | Citation chips render titles; price renders from `priceCents`; fallback state renders | A1, A3 |
| T15 | e2e | `playwright/walkthrough.spec.ts` | Full 5-step interview walkthrough on the deployed URL, citations and prices visible | A1 |
| T16 | e2e | `playwright/reload.spec.ts` | Reload mid-task restores transcript + pending question; `$30` cap updates results | A4 |
| T17 | e2e | `playwright/new-chat.spec.ts` | Saved preference badge appears in the new chat; a fresh context gets asked | A5 |
| T18 | e2e | `playwright/errors.spec.ts` | 409 notice shown and text preserved; 429 countdown; provider 503 retry works | A4 |
| T19 | ops | `scripts/smoke.sh` | Same script passes locally and on the hosted URL: session, turn, citation, price, rerun | A6 |
| T20 | ops | `db/test_seed_idempotent.py` | Running seed twice changes no rows and keeps the checksum | A6 |
| T21 | security | `api/test_rate_limit.py` | 31st turn in a minute returns 429 with `Retry-After` | A4 |
| T22 | security | `test_log_redaction.py` | Canary message, cookie value, and tokens never appear in captured logs | A5 |
| T23 | unit | `cart/cart.spec.ts` | Rejects quantities outside 1–99 and calculates totals with checked integer cents | A8 |
| T24 | component/e2e | `cart/reload.spec.ts` | Reload rehydrates current items; missing/unavailable entries are flagged and excluded from totals | A8 |
| T25 | component | `catalog/*.spec.ts` | Products and fictional services have distinct labels; unavailable items cannot be added or imply booking | A9 |
| T26 | contract | `api/test_catalog_items.py` | Category/detail reads return authoritative product and service shapes and filter by `kind` | A7 |
| T27 | integration | `turn/test_preference_provenance.py` | Current > checkpoint > saved default; only applied values are labeled; clear removes defaults | A10 |
| T28 | integration | `turn/test_policy_resume.py` | A policy interruption answers with policy evidence and retains the pending shop question | A1 |
| T29 | unit/integration | `turn/test_deadline.py` | Chat repair/provider/embedding ceilings and total deadline are enforced | A11 |
| T30 | build | H01 foundation checks | API builds; Python import/lint/start checks pass; shell and both remotes build independently | M0 |

Map check: every row of the acceptance table in [01](01-overview.md#acceptance-traceability)
names at least one test here; every test names the criterion or milestone it protects. A test
without a criterion is deleted or the criterion is amended.

## 4. Deterministic fixtures

The suite runs with `MODEL_PROVIDER=deterministic` and asserts exact text where it matters:

- `harness/tests/fixtures/chat/*.json` — one fixture per `(skill, state, digest)` used by tests.
  A missing fixture is a test failure, not a silent fallback.
- `db/seed/products.json` and `policies.json` are the only corpus; a test fixture may not add
  catalog rows, because that would let retrieval pass with data the demo does not have.
- Embeddings: hashed n-gram vectors seeded by `EMBEDDING_SEED=1337`. Re-seeding produces
  identical bytes; a checksum assertion catches accidental change.

Golden-set evaluation (not a unit test, run before a release): 12 shopper prompts with expected
skill, expected citation IDs, and a forbidden-claim list. It runs as
`make eval-golden` and prints a pass table; a new prompt is added whenever a reviewer finds a
bad answer.

## 5. Chaos checks (manual, scripted)

| Scenario | Command | Expected |
| --- | --- | --- |
| Harness restart mid-interview | `docker compose restart harness` between turns | Reload returns same checkpoint; next turn continues |
| API restart | `docker compose restart api` | Session read still works; cookie still valid |
| DB restart | `docker compose restart db` | Pools reconnect; readiness recovers within 10 s |
| Provider outage | `PROVIDER_FAIL_MODE=timeout` harness env | 503 `provider_unavailable`, revision unchanged, retry succeeds |
| Concurrent tabs | two browsers, same session | One turn commits, other gets 409 and recovers |

These are recorded as transcript snippets in the PR that introduces the feature, not run every CI
build (they take minutes and add flakiness).

## 6. Reviewer-facing evidence

The repository should make the demo auditable without a running environment:

- `docs/` (this set) explains the design and the trade-offs.
- `scripts/smoke.sh` output is pasted into the release notes for each deploy.
- A `docs/evidence/` folder (added at M6) holds: one trace across three services, one 409
  exchange, one restart transcript, and the hosted walkthrough capture. It contains no
  credentials and no visitor-identifying data beyond synthetic UUIDs.

## 7. What is deliberately not instrumented

- No distributed tracing backend. A single `requestId` plus structured logs is enough for a demo
  and avoids an untested integration.
- No APM dashboards. The readiness endpoint is the dashboard.
- No synthetic monitoring. The pre-interview runbook is the monitor, and it is honest about that.

Being explicit about these keeps a reviewer from mistaking absence for an oversight.
