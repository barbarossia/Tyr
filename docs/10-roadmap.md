# 10 — Roadmap

Seven milestones. Each one ends with something runnable and a check a reviewer could repeat.
Estimates are ideal engineering days for one person; they assume the design in this document set
is accepted and do not include waiting on provider approvals.

The original milestone sequence below is supplemented by the
[revised implementation plan](11-revised-implementation-plan.md). A partial scaffold is
preserved in commit `0d189cd`; no milestone exit criteria have been demonstrated as complete.
Implementation is stopped at the user's request. Use the revised plan for corrections,
the added shop/service requirements, and the remaining validation work.

## 1. Sequence and rationale

```mermaid
flowchart LR
  M0["M0 Foundation<br/>+ deploy spike"] --> M1["M1 Data, seed,<br/>retrieval substrate"]
  M1 --> M2["M2 Harness core:<br/>turn, skills, checkpoint"]
  M2 --> M3["M3 RAG, citations,<br/>memory"]
  M3 --> M4["M4 Public API<br/>+ identity + limits"]
  M4 --> M5["M5 Frontend:<br/>shell + remotes"]
  M5 --> M6["M6 Hosted deploy,<br/>hardening, evidence"]
```

Why this order:

- **M0 first, including a deploy spike,** because the riskiest unknowns are infrastructure
  (container egress, outbound intercept, `run_worker_first`) and not product logic. A one-day
  hello-world container behind the Worker retires that risk before any feature work.
- **Harness before API** because the API is a thin, well-understood layer over a contract that
  only exists once the harness writes turns. Building the API first would mean inventing the
  contract twice.
- **Frontend last among features** because every UI behaviour in the walkthrough is a rendering
  of stored state; building it earlier would mean mocking the state that the demo is about.
- **Deploy last** because M6 is where measurements (cold start, cost, cross-visitor isolation on
  the real domain) replace estimates.

## 2. Milestones

### M0 — Foundation and deploy spike (2 days)

Goal: an empty but real pipeline. `docker compose up --build --wait` succeeds and a public URL
serves a placeholder page and a health JSON from a container.

Tasks:

1. Repository layout from [02 §7](02-architecture.md#7-repository-layout-target); toolchain pins
   (`global.json`, `.nvmrc`, `packageManager`, `uv.lock`).
2. Angular workspace with three empty projects that build; `assemble_remotes.mjs` produces a
   manifest with dummy versions.
3. API skeleton: `/api/healthz`, `/api/readyz`, request-ID middleware, OpenAPI endpoint.
4. Harness skeleton: `/internal/v1/healthz`, pydantic settings, DB pool, migration runner.
5. Compose with `db` + `migrate` + `seed` stubs and health-gated order.
6. CI jobs from [07 §3](07-build-pipeline.md#3-pipeline-stages), deploy job disabled.
7. **Deploy spike:** Worker + one container + `/api/healthz` publicly reachable;
   `harness.internal` intercept proven by a container-to-container call; harness container
   connecting to Supabase with `enableInternet: true`.

Exit criteria:

- Clean clone → `docker compose up --build --wait` → `curl localhost:8080/api/healthz` returns 200.
- The spike URL serves the health endpoint, and its logs show container → Supabase connectivity.
- `git status` clean after a full local start (no generated files committed).

Retires risk R1 (container configuration) partially: the wiring is proven, not yet the sizing.

### M1 — Data, seed, retrieval substrate (3 days)

Goal: the database is the demo's content, and retrieval can be tested without a model.

Tasks:

1. Migration `0001_init.sql` exactly as [06 §2](06-data-cache.md#2-ddl), plus roles `tyr_app` /
   `tyr_api`.
2. Seed files with the required boundary set and deterministic IDs; idempotent seed runner.
3. Embedding job for the hosted and deterministic profiles; `embedding_models` row; HNSW index
   creation after load.
4. Eligibility and ranking queries as reusable functions with the exact-scan setting
   ([05 §5.1](05-harness-llm-rag.md#51-catalog)).
5. Tests: seed idempotency, boundary fixtures, ranking over eligible set, extension-version check.

Exit criteria:

- `GET /api/v1/catalog/products?species=cat&category=toy&maxPriceCents=2000&maxPriceMode=exclusive`
  returns exactly the expected product IDs, asserted by a test.
- Re-running migrate + seed changes nothing (`checksum` unchanged, row counts unchanged).
- A query with 5 eligible rows returns 5 ranked rows (kills the pgvector filter-after-scan
  failure mode).

### M2 — Harness core (5 days)

Goal: a turn can be executed and committed with no model involved (fixture outputs), and it
survives a process restart.

Tasks:

1. Skill registry with startup validation and the manifest schema ([05 §2](05-harness-llm-rag.md#2-skill-registry)).
2. Workflow executor: steps, branches, terminals; version pinning.
3. Turn pipeline: reserve, assemble, route, checkpoint, commit — with the two-phase transaction
   from [05 §8](05-harness-llm-rag.md#8-turn-consistency).
4. Deterministic chat and embedding providers.
5. Internal session/turn/preference routes.
6. Tests T1, T2, T7, T8, T9.

Exit criteria:

- Scripted conversation (curl) collects species → category → (missing budget) → asks; restarting
  the harness between turns keeps the pending question.
- Duplicate `turnId` returns `replayed: true` with one row; stale revision returns 409.
- Killing the process mid-turn leaves zero rows for that turn.

### M3 — Retrieval, citations, memory (4 days)

Goal: the walkthrough's intelligence is real: cited recommendations, policy answers with resume,
and cross-session preferences.

Tasks:

1. Catalog/policy retrieval wired into workflows; evidence block formatting.
2. Citation validation, claim guard, price guard, fallback paths ([05 §7](05-harness-llm-rag.md#7-generation-and-citation-validation)).
3. Policy skill with mid-workflow resume and `followUp`.
4. `MemoryStore` with Postgres and in-memory adapters; explicit-save detection; precedence.
5. Retrieval event persistence; golden-set harness (`make eval-golden`).
6. Tests T3, T4, T5, T6, T10.

Exit criteria:

- Walkthrough steps 1–3 and 5 pass at the harness level with deterministic outputs.
- An unsupported policy question returns `fallback: no_evidence` and cites nothing.
- A preference saved in session A appears via `GET /internal/v1/preferences` and is used in
  session B; clearing it removes the default.

### M4 — Public API (3 days)

Goal: the browser-facing contract exists, is hardened, and is published as OpenAPI.

Tasks:

1. Endpoint groups per [04 §1](04-backend-api.md#1-endpoint-inventory); Dapper catalog reads.
2. Visitor cookie mint/verify, CSRF check, ownership filtering, 404-on-foreign.
3. Rate limiter partitions; problem-details error mapping; harness client with circuit breaker.
4. OpenAPI + `openapi-typescript` drift job; typed DTO source generation.
5. Tests T11, T12, T21, T22.

Exit criteria:

- A foreign session and a random UUID produce identical 404 bodies.
- `X-Request-Id` appears on the response and in harness logs for the same turn.
- OpenAPI drift job fails on a hand-edited DTO and passes after regeneration.

### M5 — Frontend (5 days)

Goal: the URL a reviewer opens. Shell, two remotes, typed events, reload behaviour, citation UI.

Tasks:

1. Shell: router, `SessionStore` signals, `ApiClient`, `RemoteLoader` with degraded states.
2. Assistant remote: transcript, citation chips, preference badge, fallback and no-match states.
3. Catalog remote: grid + detail; `tyr:product-open` / `tyr:product-add-to-chat`.
4. Elements spike: `createCustomElement` under zoneless (fallback recorded in
   [03 §7](03-frontend.md#7-build-state-and-quality-defaults)).
5. Conflict, rate-limit, and retry UX; reload rehydration.
6. Tests T13, T14, T16, T17, T18.

Exit criteria:

- Manual walkthrough 1–5 in a browser against Compose.
- Reload mid-task restores the pending question; two tabs produce a visible conflict notice and
  no lost text.
- One remote fails to load → page still renders the transcript and a retry affordance.

### M6 — Hosted deploy, hardening, evidence (4 days)

Goal: the interview URL works cold, within budget, and the evidence to prove it is in the repo.

Tasks:

1. Migrations + seed applied by CI to Supabase; version check recorded.
2. Images pushed; Worker deployed with two container bindings and the intercept.
3. Pre-warm script; measured cold start; instance-type decision recorded.
4. Full acceptance run on the hosted URL: T15, T19, T20 plus the deploy checklist in
   [08 §7](08-deployment.md#7-deployment-acceptance).
5. Chaos checks from [09 §5](09-observability-testing.md#5-chaos-checks-manual-scripted),
   transcripts saved under `docs/evidence/`.
6. Cost measurement for one interview; runbook finalized.

Exit criteria:

- `./scripts/smoke.sh $PUBLIC_URL` passes twice in a row (second run proves idempotent retry).
- Cold-start measurement recorded and ≤ the 15 s budget, or the instance type raised and
  re-measured.
- Every row of [01 §Acceptance traceability](01-overview.md#acceptance-traceability) has a green
  test or a recorded evidence artifact.

## 3. Effort summary

| Milestone | Days | Cumulative | Demoable output |
| --- | --- | --- | --- |
| M0 | 2 | 2 | Public health endpoint from a real container |
| M1 | 3 | 5 | Seeded catalog + working retrieval queries |
| M2 | 5 | 10 | Scripted conversation with checkpoint/resume |
| M3 | 4 | 14 | Cited answers, policy resume, cross-session preference |
| M4 | 3 | 17 | Hardened API + OpenAPI |
| M5 | 5 | 22 | The browser walkthrough on localhost |
| M6 | 4 | 26 | The interview URL, with evidence |

26 ideal days. The realistic calendar is longer; the useful property of this ordering is that
every milestone is independently demoable, so a partial build is still a coherent story.

## 4. Risk register

| # | Risk | Likelihood | Impact | Mitigation | Owner decision needed |
| --- | --- | --- | --- | --- | --- |
| R1 | Cloudflare Containers configuration changes or differs from the shape in [08 §2](08-deployment.md#2-cloudflare-wiring) | Medium | High | M0 spike against the pinned Wrangler; keep the Worker script thin so config churn is local | No — decide by measurement at M0 |
| R2 | Angular Elements misbehaves under zoneless | Medium | Medium | M5 spike; per-remote `zone.js` fallback | No — recorded at M5 |
| R3 | Supabase Free project pauses before an interview | Medium | High | Pre-interview checklist; optional weekly keep-alive job; restore path documented | Yes — accept pause risk vs. paid plan |
| R4 | Model returns unusable structured output | Medium | Medium | One repair retry, then `no_evidence` fallback; deterministic golden set in CI | No |
| R5 | Cold start exceeds the request budget | Medium | Medium | Measure at M6, raise instance type, pre-warm | No |
| R6 | Supabase pgvector older than required | Low | High | Startup extension check fails readiness; pinned feature set (0.7+) | No |
| R7 | Scope creep: streaming, accounts, real checkout | High | Medium | Non-goals in [01](01-overview.md#non-goals) are contractual; extensions listed, not built | Yes — explicitly defer |
| R8 | Cost above expectation (model or container) | Low | Low | Per-interview cost measured at M6; `max_instances: 1`; deterministic profile for CI | Yes — budget cap |
| R9 | Citation quality regressions | Medium | High | Golden set + citation/price guards in the harness, not in prompts only | No |
| R10 | Reviewer environment lacks a modern browser or blocks cookies | Low | High | Documented browser baseline; cookie fallback message; smoke test uses a real browser | Yes — target browsers |

"Owner decision" rows are the only ones that can block a milestone; everything else has a
technical path already described in this document set.

## 5. Definition of done (applies to every milestone)

- The milestone's exit criteria are demonstrated, not asserted: a command or a screen is shown.
- Tests added in that milestone are in CI and green on a clean checkout.
- `docs/` still matches reality. A design change made during implementation updates the affected
  document in the same PR; a plan that drifts from code is worse than no plan.
- No secrets, no generated artifacts, no backup files in the diff.
- The previous milestone's exit criteria still pass (no regression by construction).

## 6. Explicitly deferred (post-demo, not planned here)

- Token streaming and the event/replay lifecycle it implies.
- Accounts, OAuth, cross-device preferences.
- Catalog admin UI, inventory sync, real checkout.
- Multi-region, read replicas, distributed rate limiting.
- Autoscaling containers above one instance, and any load testing beyond a single reviewer.

Each is additive to the contracts in this plan: the turn endpoint can grow an SSE variant, the
`MemoryStore` can gain a remote adapter, and the manifest can point at new remotes. None requires
rewriting what is described here.
