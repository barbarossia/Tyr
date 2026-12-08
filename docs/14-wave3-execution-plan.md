# Wave 3 execution plan

Objective: make the backend ready for real browser integration. Complete the data acceptance
checks, harness behavior, and public API before starting the full shell/cart task H07.

This is a plan for handoff. The current request authorizes review and planning, not application
changes or agent dispatch. Start the tasks below only when the user assigns implementation.
Hosted deployment remains out of scope.

## Inputs and baseline

Read these documents in order:

1. [`agent.md`](../agent.md): product requirements.
2. [`contracts/v1.md`](contracts/v1.md): frozen field names and behavior.
3. [Wave 2 code review](13-wave2-code-review.md): evidence and findings R01–R10.
4. [Agent execution plan](12-agent-execution-plan.md): shared ownership and reporting rules.
5. This plan and the relevant H03/H04 task definition in document 12.

The reviewed application revision is `ece4e67c11f309fb61e6792ce154ad87f6f93598`.
Use the integration commit containing this plan as the actual worker base, then refresh it
after each accepted dependency. Do not start from `main` or the original scaffold commit.
Preserve all existing work and use separate worktrees.

## Status to carry forward

| Task | Current assessment | Remaining acceptance |
| --- | --- | --- |
| H00 | Contracts and review inventory present | Keep contract changes coordinated |
| H01 | Builds and host skeleton present | Real harness startup and default test command need follow-up |
| H02 | Integrated, partial | Five live DB tests skipped; isolated database/role validation required |
| H05 | Component build and 10 tests pass | Correct filter ownership before final shell integration |
| H06 | Component build and 8 tests pass | Live integration and additional draft-correlation checks pending |
| H03 | Unfinished scaffold | Workflow/provider/memory behavior and failure tests |
| H04 | Health/API skeleton only | Business endpoints, auth/limits/contracts, and runtime SQL tests |
| H07–H10 | Not ready for acceptance | Depend on the backend and later delivery gates |

## Work packages and order

| Order | Package | Owner | Dependencies |
| --- | --- | --- | --- |
| 1 | W3-0: Restore a truthful verification entry point | Coordinator/foundation follow-up | Reviewed baseline |
| 2, parallel | W3-A: Close H02 database acceptance | Data/verification agent | W3-0 |
| 2, parallel | W3-B: Complete H03 harness | Harness agent | W3-0; existing H02 interfaces |
| 2, parallel | W3-C: Complete H04 API | API agent | W3-0; frozen internal/public contracts |
| 2, optional parallel | W3-D: Correct catalog filtering ownership | Catalog agent | W3-0; shell-owned filter decision below |
| 3 | W3-R: Independently verify the integrated backend | Read-only reviewer | W3-A, W3-B, W3-C integrated |
| 4 | H07: Shell, live chat, and cart | Shell/integration agent | W3-R pass; W3-D integrated |

W3-B and W3-C may develop against the published H02 interfaces while W3-A establishes the
live database evidence. This is conditional development, not acceptance of a failed prerequisite.
Neither task may be marked complete until its real database/cross-service checks pass.
If W3-A changes a shared interface, pause dependent integration, coordinate the change, and
provide both workers a new accepted base. Do not edit their checkouts.

## W3-0: Verification entry point and assignment preparation

Own `scripts/test-web.mjs`, shared status/index documents, and task assignment metadata.

- Correct R08 so the default web test entry point runs the implemented suites successfully.
  Report the absent shell test suite explicitly and keep its implementation assigned to H07.
- Keep assistant/catalog tests visible; do not use a blanket ignore-failure/pass-with-no-tests
  setting to manufacture coverage.
- Record the starting SHA and owner/path boundaries for every worker. No dependency upgrades
  or lockfile churn are needed just to prepare this wave.

Exit checks: default test command passes the 18 existing component tests with shell coverage
explicitly pending; existing production builds and Python unit tests remain green.

Report: `docs/handoffs/W3-0-result.md`.

## W3-A: Data acceptance and isolated test infrastructure

Own `harness/tests/conftest.py`, H02 data tests, `harness/app/db/**`,
`harness/app/memory.py`, and a focused disposable database runner under
`deploy/test-db.compose.yaml` if needed. Reserve that one deployment file from later H08 work.
Coordinate all changes to existing H02 interfaces before dependent workers consume them.

Tasks:

1. Fix R09 before enabling live role tests. Require an explicit disposable test target and
   remove fallback from application `DB_URL`. Configured acceptance infrastructure failures
   must fail the gate instead of turning into a successful run with skipped required tests.
2. Obtain a Docker-capable test runner or an equivalent dedicated PostgreSQL/pgvector cluster.
   Do not run credential-changing role tests on the demo/shared cluster.
3. Run empty/repeated migrations, checksum rejection, repeat seeding, preserved shopper state,
   price/comparator/stock/kind eligibility, exact ranking, policy retrieval, readiness, and
   Postgres memory-protocol parity.
4. Verify `tyr_api` can read and upsert visitor identity but cannot write conversations or
   preferences. Verify `tyr_app` performs the intended runtime writes.
5. Address any actual failures with focused corrections and evidence; preserve already-applied
   migrations. Update H02's report/status without claiming unit fakes prove DB acceptance.

Exit checks: all five existing live tests run without skips on the disposable target, new
safety/required-gate checks pass, and the entire Python suite remains green. Report PostgreSQL,
pgvector, and migration versions and exact invocation/environment without credentials.

Report: `docs/handoffs/W3-A-result.md`.

## W3-B: Harness completion

Own H03's files from document 12: `harness/app/main.py`, `models.py`, `providers.py`,
`skills.py`, `turn.py`, `harness/skills/**`, and new execution tests. Do not modify W3-A's
database/memory adapters without a coordinated ownership transfer.

Implement in this sequence:

1. Fix R01 and add actual packaged-manifest and lifespan tests. Startup must validate the
   complete registry and release acquired resources if startup validation fails.
2. Implement pinned workflow versions, safe missing-version recovery, and the guided
   constraint/policy/service flows. Do not silently execute version 1.0.0 for another checkpoint.
3. Fix R02 and R05 with affirmative consent, explicit clear behavior, field-origin tracking,
   inclusive saved budgets, and accurate preference labels. Keep historical transcript intact.
4. Fix R03 with one per-turn deadline/call allowance. Test extraction and generation each
   needing repair, hanging/invalid providers, timeout cancellation, and malformed embeddings.
5. Fix R06 with constrained factual output, unsupported-answer handling, and current-turn
   citations. Keep retrieved evidence audit separate from accepted/generated citation IDs.
6. Prove commit semantics using real database connections: identical retries, changed-content
   ID reuse, competing revisions, close-during-execution, process restart, and failures before
   commit. Failed work must not change revision, checkpoint, transcript, or saved preferences.
7. Prove the five-step walkthrough and seeded service recommendations through internal HTTP.

Exit checks: R01/R02/R03/R05/R06 regression cases pass, the frozen internal contract is met,
and real-database walkthrough/concurrency/restart tests pass. Mocked provider protocol tests
must remain distinct from optional hosted-model tests.

Report: `docs/handoffs/H03-result.md`, referencing this review and findings addressed.

## W3-C: Public API completion

Own `api/**`, API tests, generated `web/projects/shared/api-types.ts`, the API generation
script, and the API-role correction in `.env.example`. Keep shared component contracts and
root dependencies under coordinator control.

Implement in this sequence:

1. Fix R04 and add runtime SQL tests for preferences, catalog, details, session snapshots,
   and visitor writes using `tyr_api`, not an administrator connection.
2. Complete session/turn/preference/catalog/discovery routes, signed cookies, CSRF, ownership,
   payload bounds, rate limits, problem responses, and non-cacheable private responses.
3. Enforce the supplied UUIDv4/v7 request-ID contract, forwarding and echoing the same ID.
   Use the restricted role in the environment example and runtime configuration tests.
4. Fix R07 with correctly shared breaker state and tests spanning separate requests. Preserve
   23-second upstream timeout, `Retry-After`, replay/conflict details, and no automatic turn retry.
5. Publish complete OpenAPI and generate the UI API types with a drift check. Match error and
   success shapes to actual live internal responses.
6. Run public API-to-harness tests against W3-B/W3-A's integrated services. Test ownership
   separation, explicit preferences, unchanged revision after failure, and retry replay.

Exit checks: API tests/build and generated-type check pass; R04/R07 have regression coverage;
public five-step walkthrough passes without a UI; catalog still works while harness is down.

Report: `docs/handoffs/H04-result.md`.

## W3-D: Catalog filter correction

Own only `web/projects/catalog/**`, related component tests, and an H05 follow-up report.
No shared contract or root dependency changes are required for the planned solution.

Fix R10 by removing remote-local catalog filtering controls. Keep the remote a renderer of
server-filtered records and retain cards, details, service labels, quantity validation, and
cart/open/add-to-chat events. H07 will implement the filter controls and API requests in the
shell. Update the test that currently asserts client-side filtering so it protects the agreed
rendering/ownership behavior instead.

Exit checks: independent catalog build and applicable component tests pass. The remote has no
network calls or hidden second filtering state. H07 must prove a category/kind filter finds
records outside the API's initial 20-record slice.

Report: `docs/handoffs/W3-D-result.md`.

## W3-R: Review and acceptance gate

Use an independent read-only reviewer at an exact combined integration SHA. The reviewer
owns only `docs/handoffs/W3-R-result.md` and sanitized evidence under `docs/evidence/wave3/`.

Run the worker checks again against the combined tree. In addition to R01–R09, verify:

- Real internal/public session creation, all five walkthrough steps, and service recommendations.
- Exclusive/inclusive budget boundaries, unavailable items, no matches, unsupported policy,
  preference save/clear/override, and separate visitor identities.
- Same-turn retries, stale revision, concurrent requests, process restart, and provider outage.
- No required database tests skipped, no private content in captured logs, and matching OpenAPI.
- Existing assistant/catalog component tests and three frontend builds still pass.

Return each finding with severity, source/reproduction, owner, and exact tested revision.
Owners fix their scoped findings; the reviewer rechecks the updated SHA. Do not mark backend
readiness green based on mocked SQL, compilation, or an unexecuted test file.

## H07 handoff after acceptance

Begin the existing H07 task only after the gate above passes. Give its agent the accepted
integration SHA, generated API types, internal/public example exchanges, component result
reports, and remaining known limitations.

H07 owns shell routing, authoritative filters, API client, session restoration, live chat,
cart persistence/rehydration, integer-cent totals, and retry/error recovery. Include these
additional checks before calling the browser flow complete:

- Loading a filtered category/service finds eligible records beyond the initial page.
- An unrelated transcript update does not erase a local unsent draft. Cross-remote draft
  acknowledgement changes require a coordinated H06/shared-contract change, not a silent patch.
- A cleared saved default is absent from later generated context; historical provenance remains
  understandable when the current preference changes.
- Reloaded missing/unavailable cart items remain visible but are excluded from subtotal.
- A failed request preserves text/turn identity; a stale-revision resend uses the agreed new-turn
  semantics rather than blindly retrying a conflict.

Compose/full packaging/CI remains H08; final local acceptance remains H09. W3-A introduces
only the minimal disposable database testing support needed now. H10 and live deployment
remain separate and require user authorization.

## Assignment template

Use document 12's reusable prompt and report format. Add the selected W3 package, findings
owned, accepted prerequisites, exact base SHA, dedicated worktree/branch, and result path.
Assign only one writable owner per file group. Do not dispatch agents merely because this
document lists parallel tasks.
