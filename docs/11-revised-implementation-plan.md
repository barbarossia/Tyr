# Revised implementation plan

This plan records the documentation review and the remaining implementation work as of
2026-12-08. It supplements documents 01–10. Where those documents conflict with this plan,
use this plan for execution. [`agent.md`](../agent.md) remains the requirements authority.

## Current state and authorization

- H00 (`docs/contracts/v1.md`), H01 (`docs/handoffs/H01-result.md`), Wave 2 (`H02`, `H05`, `H06`),
  and the reviewed defect fixes (`R01`–`R10` in `docs/handoffs/copilot-review-fixes-result.md`)
  are committed on `feature/implement-shop-assistant`.
- H05 (`catalog` remote, 10 Vitest tests with shell-owned server filtering) and H06 (`assistant`
  remote, 8 Vitest tests) are verified at the component level; `shell` tests remain pending H07.
- Python unit/regression checks (45 passed) and `.NET` unit checks (2 passed) pass; H02's 5 live
  PostgreSQL + pgvector tests and H01's FastAPI `uvicorn` startup remain `blocked` until a
  disposable PostgreSQL + pgvector >= 0.7 instance is available.
- Full `H03` harness completion, `H04` business routes/auth/OpenAPI types, `H07`–`H09`, and
  separately authorized `H10` hosted deployment remain pending.
- Preserve the existing scaffold. Commit `0d189cd` on
  `feature/implement-shop-assistant` contains the partial implementation and was pushed
  to the remote. Do not roll it back as part of planning.
- Existing files cover Python harness components, initial C# contracts and infrastructure,
  SQL migrations, fictional seed data, toolchain configuration, and dependency lockfiles.
- Python lint and formatting checks passed for that scaffold. Application builds, database
  integration tests, browser tests, Compose startup, and hosted deployment were not verified.
- The frontend, public API entry point, full deployment configuration, and test suites remain
  incomplete. The scaffold is not a runnable completed application.
- This is a personal repository. Use the current integration branch and exact accepted
  prerequisite SHA for the authorized H00/H01 work; do not switch to `main` without an updated
  coordination decision. Enterprise ticket requirements and `master` conventions do not apply.

## Scope

Build a fictional pet store with category browsing, product cards, product details, and a
shopping cart. The cart supports adding and removing items, changing quantities, and showing
an accurate total. Use an LLM for product and service recommendations and conversational
chat. Support cited policy answers, interrupted shopping workflows, and explicitly saved
preferences that can be recalled in a later chat.

Use `C:\dev\gen-ai-platform` and `C:\dev\apac-harness` as read-only code references.
Adapt relevant patterns without carrying enterprise or company names into Tyr's source,
UI, prompts, configuration, seed data, or documentation. Use Tyr or fictional store names.

Real payments, checkout, order history, inventory synchronization, accounts, and real service
booking remain outside scope. A service in the cart represents a fictional offering and
does not create an appointment.

## Documentation corrections before implementation resumes

| Finding | Required correction | Affected documents |
| --- | --- | --- |
| Basic shopping and cart behavior are absent from the detailed design | Define category filters, card/detail behavior, cart ownership, persistence, quantity rules, and totals | 01, 03, 09, 10 |
| Service recommendations lack a catalog contract | Distinguish products and services through an explicit item kind and seed supported services | 03–06, 09 |
| One model call per turn conflicts with separate extraction and answer-generation steps | Specify a bounded extraction call and generation call, plus a bounded repair allowance and overall turn deadline | 01, 02, 05, 08, 09 |
| Session locking is described inconsistently around model calls | End the initial read transaction before provider work; lock and recheck during the final commit transaction | 02, 05 |
| The planned turn primary key conflicts with two transcript rows per turn | Store shopper input and the complete assistant result in one turn record; expand it into two messages when reading | 04, 06 |
| Budget is optional in one contract but requested by the walkthrough | Separate unrestricted catalog browsing from the guided recommendation workflow and define when the budget question is required | 01, 05 |
| Request-ID requirements differ between middleware and transport descriptions | Define validation, generation when absent, propagation, and response echo consistently | 02, 04, 08 |
| Internal authentication requirements conflict with headerless health probes | Define the liveness exception and authenticated readiness behavior explicitly | 04, 08 |
| Workflow version and terminal-state examples differ | Specify supported versions, checkpoint loading, missing-version behavior, and terminal states | 03–06 |
| Existing status sections still describe a documentation-only repository | Record the preserved scaffold and distinguish planned behavior from verified behavior | README, 10 |

Do not treat saving this correction list as completing the detailed contract edits. Update
the affected documents together with the implementation milestone that establishes each
contract, before dependent components are built.

## Component ownership

| Component | Owns |
| --- | --- |
| Angular shell | Routing, API calls, visitor/session state, cart state, remote loading, and error recovery |
| Assistant remote | Transcript rendering, citations, recommendation cards, follow-up prompts, and preference controls |
| Catalog remote | Product/service cards, category controls, and details; emits shopper intents to the shell |
| ASP.NET Core API | Public contracts, visitor identity, ownership checks, validation, rate limits, and catalog reads |
| Python harness | Skill routing, workflow execution, context, retrieval, provider calls, checkpoints, and conversation/preference writes |
| PostgreSQL with pgvector | Catalog, policies, sessions, atomic turn results, preferences, and embeddings |
| Cloudflare Worker | Same-origin asset serving, public API routing, and request correlation |

Keep the existing Angular, .NET, and Python service boundaries. Remotes receive snapshots
and emit typed events. The shell is their only API client.

## Execution sequence

### 1. Review the preserved scaffold

Review the existing Python, C#, SQL, dependency pins, and seed files against the corrected
requirements. Record which parts can be retained, which need correction, and which are
missing. Inspect the reference repositories for relevant session, skill-validation, and
workflow-composition patterns without copying application-specific behavior.

Check connection disposal, transaction boundaries, provider-output validation, migration
checksums, API response shapes, and explicit preference handling. Inspect the scaffold's
dependency and development-database setup before relying on it.

Exit criterion: a file-level review identifies the remaining work and its required tests.

### 2. Complete the runnable foundation — M0

Create the Angular shell and assistant/catalog projects under `web/`. Complete the .NET
application entry point and Python application startup. Add configuration validation,
liveness/readiness endpoints, and request-ID propagation.

Add Dockerfiles and Compose services for the database, migrations, seed, harness, API, and
frontend. Gate startup on successful migrations and seeding. Add CI jobs for dependency
installation, lint, tests, and builds. Keep deployment inactive until hosting is configured.

Exit criterion: a clean checkout starts locally, loads the frontend, and serves the public
health endpoint. Record the actual commands and results.

### 3. Validate data and retrieval — M1

Complete migrations and database-role provisioning. The API may read catalog and conversation
data and perform its limited visitor-identity write. The harness owns conversation and
preference writes. Keep database credentials outside committed files.

Retain deterministic seed IDs. Verify the cat-toy boundary set includes prices below $20,
exactly $20, above $20, and an unavailable item. Include fictional service records with an
explicit `kind` distinct from physical products.

Make migrations and seed operations repeatable. Detect changed applied migrations. Record
the embedding model and dimension, verify corpus coverage, and reject incompatible setup.
Filter by species, category, budget comparator, availability, and item kind before ranking.

Exit criteria: repeat seeding changes nothing; exclusive and inclusive price tests pass;
ranking returns only eligible records and does not lose eligible rows to approximate filtering.

### 4. Complete skills and conversation consistency — M2

Validate versioned manifests at startup. Implement the product/service finder, store-policy,
and saved-preferences workflows. Pin active checkpoints to a supported workflow version.
Make missing information and terminal outcomes explicit.

Use the following turn sequence:

1. Read the owned session, revision, existing turn, checkpoint, transcript window, and preferences
   from a consistent database snapshot.
2. Return the stored result for an identical retry. Reject reuse of a turn ID with different
   message content, and reject an already stale revision.
3. Release the read transaction and connection.
4. Extract new constraints, retrieve evidence, and generate the response under the turn deadline.
5. Begin a short write transaction and lock the session row.
6. Check ownership, session status, duplicate turn ID, and expected revision again.
7. Commit the shopper input, complete assistant result, checkpoint, retrieval records, revision
   increment, and any explicit preference updates together.

An identical concurrent retry returns the committed result. Different turns targeting the
same revision produce one successful commit and one conflict. Provider failure leaves the
revision, transcript, checkpoint, and preferences unchanged.

Exit criteria: missing-field, replay, reused-ID, concurrency, restart, and failure-atomicity
tests pass against the persistence implementation.

### 5. Complete grounded answers and memory — M3

Support a deterministic provider profile for repeatable tests and an explicitly configured
hosted LLM profile. The deterministic profile must exercise the same retrieval and persistence
paths; do not substitute an in-memory conversation store for integration tests.

Bound the transcript window, evidence count, provider calls, repair allowance, and overall
turn time. Define those limits consistently across the harness, API, and edge configuration.

Use retrieved records for product/service recommendations and policy answers. Validate
structured outputs and citation IDs against evidence retrieved for the current turn. Render
catalog prices from records. Unsupported policy questions receive a clear fallback; empty
catalog results ask which constraint the shopper wants to change.

A mixed turn such as "A toy. How long do I have to return it?" must update the category,
answer the policy question, and retain the pending shopping task. Save preferences only on
explicit requests. Current instructions override checkpoint fields, which override saved
defaults. Provide view, update, and clear operations and identify applied preferences in the UI.

Exit criteria: walkthrough steps 1–5 pass at the harness level. Unsupported questions,
invalid citations, service requests, preference clearing, and cross-visitor isolation are tested.

### 6. Complete the public API — M4

Implement session creation/read/close, turn submission, preference operations, skill discovery,
catalog filtering, and product/service details. Publish OpenAPI and generate frontend API types.

Add signed HTTP-only visitor cookies, CSRF checks, ownership filtering, payload limits,
rate limits, safe error responses, and request-ID propagation. Pass turn conflicts through
with the current revision. Preserve stable turn IDs for shopper-initiated retries. Define
provider/harness timeouts and circuit-breaker behavior without blocking catalog reads.

Keep session and preference responses out of shared caches. Ensure any publicly cached
catalog responses do not contain visitor-specific content or identity-setting side effects.

Exit criteria: API contract, ownership, cookie-tampering, CSRF, payload-validation, rate-limit,
error-mapping, and generated-type drift tests pass.

### 7. Build the shop and assistant UI — M5

Build independent assistant and catalog remotes loaded through a same-origin manifest.
Show a usable retry state if either remote fails. Keep routing, network access, and stores
in the shell.

The shop supports species/category filters, product/service cards, detail views, availability,
and cart controls. Store cart item IDs and quantities locally. Reload authoritative item
records to calculate totals and identify unavailable items. Validate quantities and make
clear that the displayed cart does not perform checkout or reserve appointments.

The assistant supports restored transcripts, expandable citations, recommendation cards,
saved-preference indicators, new-chat controls, and follow-up prompts. Preserve the typed
draft after errors. On a revision conflict, refresh the session and explain that the shopper
must resend the preserved message. On retry, reuse the original turn ID.

Exit criteria: browser tests cover categories, details, cart quantities/removal/totals,
cart persistence, the full walkthrough, reload, new chat, foreign visitors, and error recovery.

### 8. Complete operational validation and deployment — M6

Run focused unit tests, database integration tests, API contract tests, lint/static checks,
application builds, and browser tests. Capture repeatable results rather than reporting
readiness from successful compilation alone.

Configure Worker asset/API routing, private API-to-harness communication, container environment
variables, runtime secrets, and Supabase connectivity. Apply migrations and seed before
application promotion. Verify deployment configuration against the provider APIs available
at implementation time.

Run the same smoke test locally and on the hosted URL. Test restart recovery, retry,
concurrent turns, provider outage, visitor isolation, and remote-loading failure. Record a
correlated request trace and measure hosted cold-start behavior before choosing final sizing.

Exit criterion: all acceptance claims have passing tests or explicit evidence. Record any
unavailable checks and remaining limitations without marking the milestone complete.

## Verification and environment constraints

Docker was not available in the inspected environment. Compose startup and container tests
require a Docker-capable environment. The optional development PostgreSQL fallback in the
scaffold is unverified and cannot establish that production container behavior works.

Hosted validation requires configured Cloudflare and Supabase resources and model-provider
credentials. Keep those external steps distinct from local implementation progress. No hosted
deployment has been demonstrated by the preserved scaffold.

Add coverage for the new shop/service requirements alongside the existing T1–T22 matrix:

| Coverage | Observable behavior |
| --- | --- |
| Category and details | Filters return eligible records; opening a card shows its authoritative details |
| Cart operations | Add, remove, quantity changes, totals, and reload persistence work |
| Availability changes | A restored cart cannot silently treat unavailable items as purchasable |
| Service recommendations | Only seeded eligible services are recommended and clearly identified |
| Chat behavior | New constraints update recommendations; unsupported requests receive a useful response |
| Reference naming | Adapted source and content do not retain enterprise names from the reference repositories |

## Delivery order

Preserve the existing scaffold commit. Deliver focused changes for documentation corrections,
foundation, data/retrieval, harness consistency, grounded answers/memory, API, frontend, and
deployment. Each milestone includes matching documentation and its validation evidence.

Do not treat the scaffold, successful lint, or a pushed branch as completion of the application.
When implementation is requested and the agreed scope passes its checks, prepare a reviewable
pull request against `main` without enterprise ticket requirements. Approval and merging remain
human-controlled steps.
