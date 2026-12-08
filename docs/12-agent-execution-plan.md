# Agent execution and handoff plan

Use this document to assign bounded implementation tasks to other agents. It describes
future execution. Creating this plan does not resume implementation or dispatch agents.
An agent starts only after the user assigns a task and authorizes its execution.

For the post-Wave-2 assignments, also follow the [code review](13-wave2-code-review.md) and
[Wave 3 execution plan](14-wave3-execution-plan.md). H02 is integrated but remains partial;
the newer plan specifies conditional H03/H04 development and the mandatory live acceptance gate.

## Starting point

- Repository: `https://github.com/barbarossia/Tyr`.
- Integration branch: `feature/implement-shop-assistant`.
- Preserved scaffold: `0d189cd`.
- Revised implementation plan: `e540c64`.
- Product requirements: [`agent.md`](../agent.md).
- Current design corrections and remaining scope:
  [Revised implementation plan](11-revised-implementation-plan.md).
- This is a personal repository. No enterprise tickets or `master` branch are required.
- H00–H10 are eleven work-item owners; the coordinator is the twelfth role. The coordinator owns
  integration and shared status, not concurrent implementation edits.
- Existing implementation is partial. Python lint and formatting passed previously;
  application builds, database tests, browser tests, Compose, and deployment are unverified.

Do not start from `main` for these tasks: the preserved scaffold is on the integration
branch. The coordinator records a fresh integration commit SHA before each wave. Every
agent in that wave starts from that exact SHA, including the completed dependencies it needs.
Do not assume that `e540c64` contains this handoff document or future dependency results.

## Instructions for the coordinator

1. Confirm which tasks the user authorizes. Keep hosted deployment separate from local work.
   H00, H01, and Wave 2 (`H02`, `H05`, `H06`) are integrated (with live PostgreSQL checks noted
   as blocked without a DB server); Wave 3 (`H03`, `H04`) awaits authorization, and `H10` is not
   authorized.
2. Fetch the remote, inspect the working tree, and record the integration branch's current SHA.
3. Assign each task a named owner, its base SHA, a separate branch/worktree, and its report path.
4. Run only the tasks whose prerequisites are complete. Use the wave schedule below.
5. Accept a result only when its commits, file list, validation commands, outcomes, and
   limitations are reported. Review the actual diff and evidence.
6. Integrate one task at a time. Verify its checks against the combined tree before accepting
   the next result. Do not overwrite unrelated changes or rewrite branch history.
7. Give the next wave a new integration SHA. Workers must include accepted dependency changes.
8. Stop before merging the final PR. Approval and merging remain human-controlled.

Use separate worktrees for concurrent agents. Suggested task branch names are
`agent/tyr-h02-data` and `agent/tyr-h05-catalog`; no ticket prefix is needed. Follow the
environment's worktree tooling when available. Never let concurrent agents share a writable
checkout or index. Only the coordinator updates the integration branch.

Each worker writes its own report under `docs/handoffs/Hxx-result.md`. Reports do not replace
tests. No shared progress file has multiple writers; the coordinator owns any overall status.

## Execution waves

| Wave | Tasks | Start condition | Required result |
| --- | --- | --- | --- |
| 0 | H00 | User authorizes planning-contract work | Reviewed scaffold inventory and fixed contracts |
| 1 | H01 | H00 accepted | Buildable service/frontend skeletons and stable shared interfaces |
| 2 | H02, H05, H06 | H01 accepted | Data/retrieval, catalog remote, and assistant remote independently verified |
| 3 | H03, H04 | H02, H05, H06 integrated | Harness behavior and public API independently verified against the same contracts |
| 4 | H07 | H03 and H04 accepted | Complete browser experience against local services |
| 5 | H08 | H07 accepted | Compose, CI, packaging, and repeatable smoke commands |
| 6 | H09 | H08 accepted | Independent review and local acceptance evidence |
| 7 | H10 | H09 accepted and hosted work explicitly authorized | Verified hosted deployment and operating evidence |

H05 and H06 can finish with component fixtures while the backend is being built. H07 owns
their integration with real API responses. H04 can test against the frozen internal contract
while H03 is active; its final cross-service checks occur in H07 and H09.

If a wave's dependency fails, keep independent work already authorized, but do not claim the
dependent exit criterion passed. Do not replace a failing real integration with a mock.

## Shared ownership rules

| Area | Writer | Other agents' behavior |
| --- | --- | --- |
| `package.json`, `pnpm-lock.yaml`, toolchain pins | H01, then coordinator | Request a dependency change; do not regenerate shared lockfiles concurrently |
| `harness/pyproject.toml`, `harness/uv.lock` | H01, then coordinator | Report needed changes for a separate coordinated commit |
| `web/projects/shared/contracts.ts` | H01, then coordinator | Treat as a stable component contract |
| `web/projects/shared/api-types.ts` | H04 generator | Regenerate from OpenAPI; do not edit by hand |
| SQL schema and seed data | H02 | Request schema changes through the coordinator |
| `harness/app/db/**` and `harness/app/memory.py` | H02 | H03 consumes the published repository/memory interfaces |
| Harness turn, provider, and workflow modules | H03 | H04 consumes the internal HTTP contract |
| Public API source and tests | H04 after H01 | Other agents do not patch API internals |
| Shell, catalog, and assistant sources | H07, H05, H06 respectively | Emit typed intents and respect shell state ownership |
| Compose, containers, edge, CI | H08, then H10 | Request interface/configuration changes explicitly |
| `docs/README.md`, overall roadmap/status | Coordinator | Workers update only assigned design docs and their own reports |

H01 hands its API and frontend skeleton files to the later named owners when it completes.
The writer column applies after that transfer. Ownership changes must be recorded before
another agent edits those files.

## H00: Review the scaffold and freeze contracts

Owner: contract/documentation agent. Prerequisite: none.

Own `docs/01-overview.md` through `docs/10-roadmap.md` and new artifacts under
`docs/contracts/`. Read application code without editing it. The coordinator handles index
and overall status changes.

Tasks:

1. Review every existing application module and record retain/fix/missing findings with paths.
   Inspect the read-only reference repositories for relevant patterns without copying enterprise names.
2. Resolve all contradictions listed in document 11 before parallel implementation begins.
3. Define examples and schemas for product/service records, catalog results, session snapshots,
   turn success/replay/conflict, preferences, problem responses, and remote props/events.
4. Specify the budget question and explicit budget-skip behavior, product/service distinction,
   policy interruption, saved-default precedence, and preference provenance after clearing.
5. Specify transaction/replay semantics, workflow versions, request IDs, health authentication,
   provider-call/repair limits, and compatible harness/API/edge timeouts.
6. Define cart quantity bounds, unavailable-item handling, currency/total rules, and local
   persistence. No real purchase or appointment is made.
7. Map every requirement to a test ID, retaining T1–T22 and adding explicit shop/service tests.

Exit evidence: a path-level review, consistent contract examples, the updated test mapping,
and a list of any decisions that truly need user input. Do not leave an interface unresolved
when a dependent task needs to implement it.

## H01: Complete the buildable foundation

Owner: foundation agent. Prerequisite: H00.

Own root build/toolchain files, minimal API entry point, Angular workspace configuration and
project skeletons, shared component contracts, `harness/app/config.py`, and initial health
startup wiring. Coordinate changes to `harness/app/main.py` before its ownership moves to H03.
Do not implement shopping, provider, or workflow features in this task.

Tasks:

1. Verify existing dependency pins against package registries and the installed toolchain.
   Keep exact resolved versions in lockfiles; do not blindly upgrade the stack.
2. Make the .NET application build and expose its documented health/OpenAPI foundation.
3. Make the Python app import/start with validated configuration and clear health behavior.
4. Create shell, assistant, and catalog Angular projects that build independently. Establish
   typed shared props/events and basic Angular Elements registration.
5. Replace broken root script targets with working build/type-check commands. Define the
   remote output locations and provide a basic assembly command for H08 to package.
6. Write exact local development commands and a configuration example containing placeholders.

Exit evidence: clean locked dependency installs, .NET build, Python lint/import/start checks,
and three Angular builds. Configuration failures must not expose credentials. Database-backed
readiness is completed with H02; Compose is completed with H08.

## H02: Complete database, seed, retrieval, and memory adapters

Owner: data agent. Prerequisite: H01.

Own `db/**`, `harness/app/db/**`, `harness/app/memory.py`, and data/retrieval/memory adapter
tests under `harness/tests/`. Update document 06 for actual schema and adapter decisions.

Tasks:

1. Review the initial migration before use. If it has already been applied outside disposable
   local databases, preserve it and use a new migration for corrections.
2. Provision runtime roles with the documented privileges and credentials supplied externally.
3. Prove migration checksums, ordered application, seed idempotency, stable IDs, and the
   exclusive/inclusive $20 boundaries. Seed must not mutate shopper conversation state.
4. Support physical products and fictional services, unavailable items, and catalog details.
5. Apply all eligibility constraints before ranking. Verify embedding model, dimension,
   extension version, corpus coverage, and readiness behavior.
6. Finish Postgres and in-memory preference adapters against the same protocol tests. Keep
   in-memory adapters out of persistence integration tests.
7. Publish the repository and memory interfaces needed by H03 in the result report.

Exit evidence: tests against PostgreSQL with pgvector for empty/repeat migrations, modified
migration rejection, repeat seed, price boundaries, stock/kind filters, exact eligible ranking,
role permissions, and visitor-separated memory. An unavailable database is a blocked check,
not a passing test.

## H03: Complete harness execution and LLM behavior

Owner: harness agent. Prerequisites: H02 and H00's internal contract.

Own `harness/app/main.py`, `models.py`, `providers.py`, `skills.py`, `turn.py`,
`harness/skills/**`, new harness execution modules, and their tests. Consume H02's adapters.
Update document 05 and the harness-specific portions of document 02.

Tasks:

1. Validate manifests and allowed actions at startup. Reject duplicate IDs, unsupported
   versions/actions, and invalid workflow paths. Resume checkpoints using their pinned versions.
2. Implement the agreed read/execute/atomic-commit sequence. Release DB resources during model
   calls. Recheck ownership, session status, duplicate IDs, and revision at commit time.
3. Test sequential and concurrent identical retries, reused IDs with changed content, competing
   revisions, close-during-turn, provider failure, and restart recovery.
4. Implement missing-field collection, constraint refinement, mixed policy/shopping turns,
   product/service recommendations, unsupported-question fallback, and no-match follow-up.
5. Bound context, provider calls, repairs, embedding queries, and total turn time. Test hosted
   provider protocol handling with a local HTTP test server, including malformed responses.
6. Validate citations against this turn's retrieved evidence. Keep displayed prices authoritative.
   Persist actual retrieved IDs for audit even when generated citations are rejected.
7. Save preferences only on explicit requests; support clearing and overriding saved defaults.
   Label only preferences actually applied to the response.
8. Use structured, correlated events without logging messages, tokens, cookies, or preference values.

Exit evidence: deterministic five-step walkthrough, service recommendation, failure atomicity,
concurrency/replay tests, malicious/invalid provider output tests, and preference isolation.
Report hosted-model testing separately from deterministic and local protocol tests.

## H04: Complete the public .NET API

Owner: API agent. Prerequisites: H02 and H00's public/internal contracts.

Own `api/**`, API tests, `web/projects/shared/api-types.ts`, and an API-type generation script
under `scripts/`. Update document 04. Do not change harness or remote internals.

Tasks:

1. Complete all documented session, turn, preference, discovery, catalog, detail, and health routes.
2. Implement signed visitor identity, expiry/tamper checks, CSRF, ownership checks, payload bounds,
   rate limits, request-ID propagation, and consistent problem responses.
3. Keep conversation writes in the harness. Fix/review connection disposal and limited visitor
   upserts in the existing read-model draft.
4. Keep catalog responses free of visitor-specific content and cookie-setting cache hazards.
   Mark sessions/preferences as non-cacheable.
5. Forward replay/conflict behavior correctly. Implement the agreed timeout/circuit breaker
   without silently retrying turn writes or disabling catalog reads.
6. Generate OpenAPI types and provide a drift check. Include every response needed by the UI.

Exit evidence: API build and tests for cookie tampering, CSRF, ownership, payload validation,
rate limiting, unavailable harness, error mapping, catalog filters/ETags, and type generation.
Final live API-to-harness acceptance occurs in H07/H09.

## H05: Build the catalog remote

Owner: catalog agent. Prerequisite: H01.

Own `web/projects/catalog/**` and its component tests. Consume frozen shared contracts.
Do not add API clients, shell stores, routing state, or shared dependencies independently.

Implement accessible product/service cards, category/species control intents, details,
availability, empty/loading/error states, and open/add-to-chat/add-to-cart events. Render
prices from integer cents. Clearly identify services without implying a real appointment.
The shell owns filtering requests and cart mutation.

Exit evidence: independent remote build and component tests for cards, detail props,
authoritative prices, unavailable-item controls, service labels, and typed event payloads.

## H06: Build the assistant remote

Owner: assistant agent. Prerequisite: H01.

Own `web/projects/assistant/**` and its component tests. Consume frozen shared contracts.
Do not add direct network access or mutate shared session state.

Implement transcript rendering, expandable citation chips, recommendation cards, follow-up
prompts, applied-preference labels, preference-clear/new-chat/retry intents, and accessible
composer controls. Display provided busy, fallback, conflict, and rate-limit states. Define
draft ownership with H01's contract so H07 can preserve text after errors.

Exit evidence: independent build and component tests for citations, prices, provenance,
fallbacks, disabled/countdown states, draft preservation, and typed events. No unsafe HTML
rendering of model or evidence text.

## H07: Integrate the shell, cart, and live conversation

Owner: shell/integration agent. Prerequisites: H03, H04, H05, H06.

Own `web/projects/shell/**`, shell tests, and integration specifications under
`web/tests/`. Update document 03. Consume generated API types and shared component contracts.

Tasks:

1. Implement navigation, same-origin API access, session creation/restoration, snapshot updates,
   and independent remote loading with retries and a usable degraded display.
2. Wire category/species/item-kind filters and detail routes to authoritative API data.
3. Implement cart add/remove/quantity operations, integer-cent totals, and persistence of item
   IDs/quantities. Rehydrate from current catalog records and handle unavailable/deleted items.
4. Wire turn intents, recommendations, add-to-chat, new chat, and preference controls.
5. Preserve drafts after failures; retry with the same turn ID; refetch on revision conflicts;
   respect retry timing without silently resubmitting conflicting turns.
6. Verify the five-step walkthrough using the actual API, harness, and database. Add service
   shopping and cart interactions to the browser path.

Exit evidence: browser walkthrough, reload, new-chat memory, cart reload/totals, remote failure,
409, 429, provider-unavailable retry, and fresh-visitor tests against local services.

## H08: Package local services and CI

Owner: delivery agent. Prerequisite: H07.

Own `deploy/**`, `.github/workflows/**`, remote assembly/package scripts, smoke/prewarm scripts,
and operational tests. Keep H04's API-type generator intact. Update documents 07 and 08.

Tasks:

1. Create container builds and health-gated Compose startup for DB, migrate, seed, harness,
   API, and web. Use the same schema and seed as the hosted design.
2. Assemble versioned remote assets and their integrity manifest. Verify both remotes can load
   their complete chunk/style dependencies. Handle same-version/different-bytes conflicts.
3. Configure SPA and API routing so API paths never receive HTML fallback responses.
4. Add CI for locked installs, lint, unit/integration tests, builds, API-type drift, browser
   acceptance, and the agreed bundle budgets. Keep live deployment disabled.
5. Provide a repeatable smoke command and restart test. Document secret/config injection without
   committing usable credentials. Review the optional development DB fallback separately.

Exit evidence: clean Compose start and smoke pass, repeated start/seed, API/harness restart
with retained state, independent remote loading, and CI-equivalent commands on the same SHA.
If Docker is unavailable, report the missing checks and arrange a Docker-capable runner;
do not mark this task complete from a different database fallback.

## H09: Independently review and verify local acceptance

Owner: read-only reviewer/acceptance agent. Prerequisite: H08.

Read all code and evidence at an exact integration SHA. Own only
`docs/handoffs/H09-result.md` and sanitized evidence under `docs/evidence/local/`.
Update test-matrix status through the coordinator. Do not patch production code during review.

Run all local acceptance checks and review ownership boundaries, transactions, isolation,
citation handling, preference consent/provenance, cache safety, cart totals, remote loading,
and enterprise-name leakage. Include failure paths and the existing T1–T22 requirements.
Record commands, results, revision, and environment; omit secrets and real visitor data.

Exit evidence: findings with severity, file/line references, reproduction steps, and a complete
pass/fail/blocked matrix. Owners fix accepted findings in their scopes, then the reviewer
rechecks the new exact SHA. Local readiness requires no unresolved blocking findings and
no missing local acceptance checks. Hosted checks remain explicitly pending H10.

## H10: Deploy and verify the hosted demo

Owner: hosted delivery agent. Prerequisites: H09, user authorization for hosted work, and
available Cloudflare/Supabase/model configuration. Missing credentials block only this task.

Own hosted configuration under `deploy/`, deployment workflow steps, operating documentation,
and sanitized evidence under `docs/evidence/hosted/`.

Validate current provider APIs and deploy the schema/seed, container images, Worker, and
static assets in the agreed order. Keep the harness private while allowing the database and
provider egress it needs. Inject runtime secrets through the hosting platform.

Run the same smoke and browser walkthrough against the public URL. Verify restart recovery,
visitor isolation, request correlation, remote loading, cold starts, and rollback instructions.
Enable automated deployment only within the user's authorization.

Exit evidence: public URL, deployed SHA/image/manifest versions, smoke/browser results,
sanitized trace, measured cold-start results, and documented operating limits. Do not infer
hosted success from local tests or a deployment command's exit status alone.

## Reusable assignment prompt

Copy this prompt to an agent and replace every placeholder. Attach or link this document.

```text
Repository: https://github.com/barbarossia/Tyr
Workspace: <dedicated worktree path>
Task: <Hxx and title from docs/12-agent-execution-plan.md>
Base commit: <exact integration SHA containing accepted prerequisites>
Working branch: <agent/tyr-hxx-description>
Authorized scope: <planning only OR implement the named task>
Owned paths: <copy the task's ownership boundaries>
Report: docs/handoffs/<Hxx>-result.md

Read agent.md, docs/11-revised-implementation-plan.md, this execution plan,
the named task, its frozen contracts, and relevant design docs before editing.
Confirm prerequisite reports and their commits exist on your base.

You are not alone in the codebase. Preserve other contributors' changes.
Do not revert the existing scaffold or edit another task's owned files.
Request coordinated changes for shared contracts, dependencies, and lockfiles.
Use the reference repos read-only and do not retain their enterprise names.
Do not add features outside the task or claim tests you did not run.

If authorized to implement, finish this task and its tests only. Commit the
focused result and push your assigned branch. Return the exact commit SHA,
changed paths, commands/results, limitations, and report path. Do not merge,
deploy, dispatch other agents, or open a final integration PR unless separately
assigned. If planning only, return the proposed changes without editing code.
```

## Required result report

Use the following fields in each agent's result report:

```text
Task:
Owner:
Base SHA:
Result SHA:
Branch:
Status: complete | partial | blocked
Prerequisite commits/reports checked:
Changed paths:
Behavior delivered:
Validation: command, working directory, environment, exit/result
Acceptance criteria: pass | fail | blocked for each required check
Known issues and skipped checks:
Contract/dependency changes requested:
Evidence paths:
Next task that can start:
```

Screenshots and summaries supplement command/test evidence. They do not prove persistence,
atomicity, isolation, or hosted routing by themselves. Mark a task complete only when its
required exit checks pass. Partial work can be committed and pushed for preservation if it
is clearly identified as partial and is not promoted as a passing milestone.

## Final integration handoff

The coordinator reviews the combined diff, confirms the acceptance matrix, updates the docs
index/status, and pushes the integration branch. Prepare a PR against `main` only when that
delivery step is authorized. Use the available PR workflow while honoring this personal
repository's explicit exemption from enterprise ticket requirements.

The final report distinguishes local completion from hosted completion, lists remaining
blocked checks, links the result reports, and identifies the exact reviewed commit. Do not
merge or describe the application as complete while required acceptance checks remain open.
