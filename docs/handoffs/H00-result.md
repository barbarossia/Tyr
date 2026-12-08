# H00 result — Review scaffold and freeze contracts

**Base:** `3ac92e6df77d6721f487086676e82ad5732c8bbe` on
`feature/implement-shop-assistant`  
**Scope:** planning and contracts only; no application code changed.

## Scaffold inventory

| Area | Retain | Finding / next owner |
| --- | --- | --- |
| `api/Tyr.Api/Contracts.cs` | Existing typed DTOs and JSON context | H04 reviews public contract parity and error mapping. |
| `api/Tyr.Api/VisitorCookie.cs` | HMAC cookie skeleton | H04 completes middleware, CSRF, ownership, rotation, and tests. |
| `api/Tyr.Api/HarnessClient.cs` | HTTP forwarding and simple circuit-breaker draft | H04 adds authenticated calls, bounded timeout, correlation, and complete failure mapping. |
| `api/Tyr.Api/ReadModel.cs` | Catalog and snapshot query draft | H04 reviews query shapes, ownership, connection disposal, and the unnecessary continuation in `TouchVisitor`. |
| `api/Tyr.Api/Tyr.Api.csproj` | .NET 10 SDK-style project and explicit package pins | H01 adds host entry point; no tests or `Program.cs` are tracked. |
| `harness/app/__init__.py` | Package marker | Retain. |
| `harness/app/config.py` | Typed Pydantic settings and secret wrappers | H01 validates app startup; H03 adds remaining limits/config. |
| `harness/app/db/__init__.py` | Package marker | Retain. |
| `harness/app/db/migrate.py` | Ordered checksum-aware migration runner | H02 tests checksum integrity and applied-migration behavior. |
| `harness/app/db/seed.py` | Deterministic product/policy upsert and embedding draft | H02 fixes/verifies full idempotency and data coverage. |
| `harness/app/db/store.py` | Persistence/query draft | H02 owns schema and adapter correctness; H03 consumes its interfaces. |
| `harness/app/main.py` | FastAPI routes and middleware draft | Does not export `app`; H01 fixes import/start wiring. H03 owns execution endpoints and behavior. |
| `harness/app/memory.py` | MemoryStore protocol and two draft adapters | H02 owns parity and persistence tests. |
| `harness/app/models.py` | Typed request/constraint/skill models | H03 expands startup validation and schema coverage. |
| `harness/app/providers.py` | Deterministic and HTTP provider draft | H03 bounds calls/deadlines and validates malformed provider responses. |
| `harness/app/skills.py` | YAML discovery and basic registry | H03 validates manifest references and pinned workflow versions. |
| `harness/app/turn.py` | Existing turn transaction and response draft | H03 fixes/validates replay, race, interruption, citation, preference, and atomicity behavior. |
| `harness/skills/product-finder.yaml`, `store-policy.yaml`, `saved-preferences.yaml` | Three versioned workflow manifests | H03 owns complete schema validation and tests. |
| `db/migrations/0001_init.sql` | Initial schema, including one-row turn result and `kind` | No evidence it has been applied. Preserve it; H02 must use a new migration for corrections after checking its deployment state. |
| `db/seed/products.json`, `db/seed/policies.json` | Stable IDs, price boundary set, unavailable product, services, and fictional policy passages | Keep as the initial corpus; H02 verifies seed idempotency and retrieval coverage. |
| Root `package.json`, lockfiles, `.nvmrc`, `global.json`, `harness/pyproject.toml`, `harness/uv.lock` | Locked dependency/toolchain baseline | Root web commands refer to missing `web/`; root `start` and e2e scripts refer to missing files. H01 replaces broken targets and creates the Angular workspace. |
| `docs/01–10` and `agent.md` | Requirements and broad design intent | Several examples disagree on transaction ordering, turn storage, request IDs, model-call budget, cart/service semantics, and branch base; decisions are frozen below. |
| Tests | None are tracked | No build, database, API, or browser acceptance claims are established by this scaffold. Planned checks are mapped in `docs/09-observability-testing.md`. |

The named study-note files cited in the design were not present in the tracked files of the
provided reference checkouts. Read-only general workflow and configuration material was
reviewed for layering and explicit settings validation; no application-specific code or names
were transferred.

## Frozen contract and decisions

The canonical examples and invariants are in [`docs/contracts/v1.md`](../contracts/v1.md).
Important resolutions:

1. A turn performs a consistent read without holding a row lock during provider work, releases
   the connection, then locks and rechecks ownership, status, replay ID, and revision before
   atomic commit.
2. One turn row stores the shopper message and complete successful assistant result. Snapshot
   reads expand it to the two transcript messages. Identical retries replay; changed-content ID
   reuse and stale revisions return distinct 409 problems.
3. Product and service are `kind` values on one catalog record; services are fictional and
   cart entries never book appointments. Cart stores item IDs and bounded quantities only,
   rehydrates current records, and excludes unavailable records from totals.
4. Guided recommendations require a budget before retrieval; catalog browsing may omit the
   budget. `under` is exclusive, `up to` is inclusive. A saved budget is an inclusive maximum.
5. Explicit preferences are limited to species, category, and budget. Current request overrides
   checkpoint, checkpoint overrides saved defaults, and only actually applied saved keys are
   reported. Clearing deletes the default.
6. A turn is bounded by 20 seconds, two primary chat calls, one repair call total, and two
   embedding calls. API-to-harness timeout is 23 seconds; edge response budget is 30 seconds.
7. Browser request IDs are optional. Edge/API creates UUIDv7 when absent, validates supplied
   IDs, propagates one value internally, and echoes it. Internal health liveness alone is
   unauthenticated; readiness and all other internal routes are authenticated.
8. The implementation base is the authorized current integration branch, not `main`; hosted
   deployment is not authorized by H00/H01.

## Planned test mapping additions

T1–T22 are retained. T23–T29 cover cart arithmetic/quantity, cart rehydration and availability,
service labels and availability, catalog record parity, preference precedence/provenance/clear,
policy interruption/resume, and provider deadline/repair limits. T30 covers H01's host startup,
configuration validation, OpenAPI/health foundation, and independent Angular builds. They are
planned checks, not passing results.

## Decisions requiring later owner input

These do not block H01: the acceptable hosted database plan/pause risk, a hosted spend cap,
and the final supported browser matrix. Hosted provider credentials and any deployment remain
external and unrequested. No unresolved contract decision blocks the H01 foundation.

## Validation and limitations

- Reviewed all tracked application, migration, seed, dependency, and design files listed above.
- Confirmed installed Node 24, pnpm 10, and .NET 10; Docker is unavailable.
- No application tests existed to run for this documentation/contract-only handoff.
- H01 implementation and build validation are a separate task and are not claimed complete.
