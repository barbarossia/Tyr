# H02 result — Complete database, seed, retrieval, and memory adapters

- **Task:** H02 — Complete database, seed, retrieval, and memory adapters
- **Owner:** H02 data agent
- **Base SHA:** `0ab5b44786073feb7426797c371b0ce929f6f2eb`
- **Result SHA:** Recorded as the commit on `agent/tyr-h02-data`
- **Branch:** `agent/tyr-h02-data`
- **Status:** `partial` (offline implementation, lint, formatting, and 22 unit/protocol tests pass; live PostgreSQL + pgvector verification is `blocked` because Docker and local PostgreSQL are unavailable in this environment)
- **Prerequisite commits/reports checked:** `0ab5b44786073feb7426797c371b0ce929f6f2eb`, `docs/handoffs/H00-result.md`, `docs/handoffs/H01-result.md`

## Changed paths

- `db/migrations/0002_roles_and_indexes.sql`
- `harness/app/db/migrate.py`
- `harness/app/db/roles.py`
- `harness/app/db/seed.py`
- `harness/app/db/store.py`
- `harness/app/memory.py`
- `harness/tests/__init__.py`
- `harness/tests/conftest.py`
- `harness/tests/test_migrations.py`
- `harness/tests/test_seed.py`
- `harness/tests/test_store_retrieval.py`
- `harness/tests/test_memory_protocol.py`
- `harness/tests/test_postgres_integration.py`
- `docs/06-data-cache.md`
- `docs/handoffs/H02-result.md`

(`db/migrations/0001_init.sql`, `db/seed/products.json`, and `db/seed/policies.json` were verified and preserved unchanged.)

## Behavior delivered

1. **Migrations and indexes (`0001_init.sql`, `0002_roles_and_indexes.sql`, `harness/app/db/migrate.py`):**
   - Preserved `db/migrations/0001_init.sql` unchanged.
   - Added `db/migrations/0002_roles_and_indexes.sql` with `turns_by_session_seq` and `retrieval_by_turn` indexes, plus idempotent `NOLOGIN` creation and least-privilege grants for `tyr_app` and `tyr_api`.
   - Hardened `migrate.py` with numeric version ordering (`discover_migrations`), duplicate/bad-filename rejection, checksum verification (`migration_checksum`), and `apply_migrations(conn, migrations_dir)` rejection of modified applied migrations.
2. **Runtime role provisioning (`harness/app/db/roles.py`):**
   - Added parameterized `provision_roles` / `provision_roles_connection` that apply `LOGIN` credentials from externally supplied `TYR_APP_PASSWORD` / `TYR_API_PASSWORD` (no hardcoded secrets) and enforce schema/table/sequence privileges (`tyr_app` full RW + sequences in `tyr`; `tyr_api` `SELECT` on all tables + `INSERT, UPDATE` on `tyr.visitors`).
3. **Seed corpus and idempotency (`db/seed/*.json`, `harness/app/db/seed.py`):**
   - Verified the 24-item catalog (including cat-toy boundary prices `<2000`, `2000`, `>2000`, unavailable `prod_sold_out_mouse`, and fictional services `prod_nail_trim` and `prod_bath_visit`) and 4-doc / 11-passage policy corpus.
   - Updated `seed.py` to build per-model partial HNSW indexes (`WITH (m = 16, ef_construction = 64) WHERE model_id = '<model_id>'`), safely clean up `conn`/`providers`, and keep shopper conversation tables untouched.
4. **Store, retrieval, and readiness (`harness/app/db/store.py`):**
   - Tightened `ELIGIBILITY` (`$4::boolean IS TRUE`), clamped `catalog(..., limit)` to `1..50` while supporting optional `in_stock=None`/`False` and `kind`, added `get_product` and `ensure_visitor`, and preserved exact ranking (`SET LOCAL enable_indexscan=off` inside a `readonly=True` transaction with `WITH eligible AS MATERIALIZED (...) LIMIT 5`).
   - Expanded `readiness(pool, model_id)` to verify `pgvector >= 0.7`, `embedding_models` (`dimension = 1536`, `metric = 'cosine'`), non-empty `products` and `policy_passages` with zero missing embeddings for `model_id`, `schema_migrations`, and `seed_versions`.
5. **Memory adapters (`harness/app/memory.py`):**
   - Standardized `MemoryStore`, `PostgresMemory`, and `InMemoryStore` with strict validation of the three supported preference keys and values (including rejecting `None`, booleans, and invalid keys on `upsert`/`delete`), defensive dictionary copies on `InMemoryStore.read`, and visitor isolation.

## Published repository and memory interfaces for H03

### `harness/app/db/store.py`

Pool initialization invariant: `asyncpg.create_pool(..., init=store.init_connection)` MUST be configured so `jsonb` columns encode/decode as Python dicts/primitives/lists.

- `init_connection(conn) -> None`: Registers `jsonb` codec on an `asyncpg` connection.
- `class Problem(Exception)`: `(status: int, code: str, **details)` domain error raised for HTTP-mapped failures (for example `Problem(404, "session_not_found")`).
- `ensure_visitor(conn, visitor_id: UUID) -> None`: Idempotently inserts/updates `tyr.visitors(visitor_id)`.
- `require_session(conn, session_id: UUID, visitor_id: UUID, lock: bool = False) -> asyncpg.Record`: Verifies active owned session (optionally `FOR UPDATE`); raises `Problem(404, "session_not_found")` otherwise.
- `create_session(conn, visitor_id: UUID) -> dict`: Creates an active session (requires visitor row in `tyr.visitors`) and returns `SessionSnapshot` dict.
- `snapshot(conn, session_id: UUID, visitor_id: UUID) -> dict`: Expands each `turns` row into user + assistant `SessionMessage` entries sharing `turnId`, plus `revision`, `workflow`, and `preferences`.
- `workflow(checkpoint) -> dict`: Maps `tyr.checkpoints` row (or `None` -> `idle`) to `WorkflowSnapshot`.
- `preferences(conn, visitor_id: UUID) -> list[dict]`: Returns `[{"key", "value", "label"}]` ordered by `key`.
- `upsert_preference(conn, visitor_id: UUID, key: str, value: str | int) -> None`: Upserts explicit preference into `tyr.preferences`.
- `catalog(conn, species=None, category=None, max_price=None, inclusive=False, in_stock: bool | None = True, kind=None, limit: int | None = 20) -> list[dict]`: Filters `tyr.products` via `ELIGIBILITY`, clamps `limit` to `1..50`, orders by `(price_cents, product_id)`. `in_stock=None` or `False` includes out-of-stock records.
- `get_product(conn, product_id: str) -> dict | None`: Returns single `CatalogItem` dict or `None`.
- `ranked_products(conn, fields: Constraints, embedding: list[float], model_id: str) -> list[dict]`: Executes exact cosine ranking over `WITH eligible AS MATERIALIZED (...)` (`in_stock=True`) inside a `readonly=True` transaction with `SET LOCAL enable_indexscan=off`, returning up to 5 `CatalogItem` dicts.
- `policy_evidence(conn, topic: str, embedding: list[float], model_id: str) -> list[dict]`: Returns up to 3 `Citation`-shaped dicts (`id`, `kind='policy'`, `title`, `excerpt`, `url=None`) filtered by `topic`, `model_id`, and cosine similarity `>= 0.35`.
- `readiness(pool: asyncpg.Pool, model_id: str) -> dict`: Returns `{"status": "ok", "db": "ok", "schemaVersion": int, "seedChecksum": str}` or raises `RuntimeError`.

### `harness/app/memory.py`

- `SUPPORTED_PREFERENCE_KEYS = ("preferredSpecies", "preferredCategory", "preferredBudgetCents")`
- `class MemoryStore(Protocol)`:
  - `async def read(self, visitor_id: UUID) -> dict[str, str | int]`
  - `async def upsert(self, visitor_id: UUID, key: str, value: str | int) -> None`
  - `async def delete(self, visitor_id: UUID, key: str) -> None`
- `class PostgresMemory(pool: asyncpg.Pool)`: Implements `MemoryStore` against `tyr.preferences` (requires `visitors` row and `init_connection` on pool).
- `class InMemoryStore()`: Deterministic in-memory `MemoryStore` for unit/protocol tests only.

### `harness/app/db/migrate.py`, `seed.py`, `roles.py`

- `migrate(settings: Settings) -> dict[str, list[str]]` / `apply_migrations(conn, migrations_dir: Path) -> dict[str, list[str]]`
- `seed(settings: Settings) -> dict[str, bool | str]` / `seed_connection(conn, settings: Settings, providers: Providers) -> dict[str, bool | str]`
- `provision_roles(db_url: str, *, app_password: str | None = None, api_password: str | None = None, apply_grants: bool = True) -> dict[str, list[str]]`

## Validation

Working directory: `C:\Users\zhangb8\mywork\Tyr-h02\harness` (Windows 11, Python 3.13.14 via `uv`, Docker/PostgreSQL unavailable):

- `uv run --project . ruff check app tests` — passed (`All checks passed!`)
- `uv run --project . ruff format --check app tests` — passed (`20 files already formatted`)
- `uv run --project . pytest -v` — `22 passed, 5 skipped in 0.24s`
  - Passed (22): migration invariants/ordering/checksum tamper rejection (mock conn), role validation/SQL builders, seed corpus boundary & deterministic embedding checks, seed idempotency (mock conn), `ELIGIBILITY` & `catalog`/`ranked_products`/`policy_evidence`/`readiness`/`snapshot` unit checks, and `InMemoryStore` `MemoryStore` protocol suite.
  - Skipped/Blocked (5): `test_postgres_memory_satisfies_memory_protocol` and all 4 tests in `test_postgres_integration.py` (`Postgres integration blocked: TYR_TEST_DB_URL / DB_URL is not set`).
- `git diff --check` from `C:\Users\zhangb8\mywork\Tyr-h02` — passed (no whitespace errors).

## Acceptance criteria

| Check | Outcome | Notes |
| --- | --- | --- |
| Empty and repeat migrations against Postgres | `blocked` | Unit logic passed with fake connection; live Postgres check blocked without DB server |
| Modified applied migration rejection | `blocked` | Unit logic passed with fake connection; live Postgres check blocked without DB server |
| Repeat seed idempotency & no conversation mutation | `blocked` | Corpus/checksum/unit checks passed; live Postgres check blocked without DB server |
| Exclusive vs inclusive $20 boundaries & stock/kind filters | `blocked` | Offline boundary & SQL parameter checks passed; live Postgres check blocked |
| Exact eligible ranking (`SET LOCAL enable_indexscan=off` + `MATERIALIZED`) | `blocked` | SQL/transaction structure unit check passed; live Postgres check blocked |
| Role permissions (`tyr_app` vs `tyr_api`) | `blocked` | DDL/grants/parameterized provisioning unit-tested; live Postgres check blocked |
| `MemoryStore` protocol parity & visitor isolation | `partial` | `InMemoryStore` passed all protocol checks; `PostgresMemory` blocked without DB server |
| Lint, format, offline unit & contract suite | `pass` | `ruff check`, `ruff format --check`, and 22 pytest tests passed |

## Known issues and skipped checks

- Docker and local PostgreSQL are unavailable in this environment (and `scripts/dev-db.mjs` fails on `@electric-sql/pglite/vector`), so all 5 real PostgreSQL + pgvector tests skipped cleanly via `pg_db_url`. Run `TYR_TEST_DB_URL=postgresql://postgres:...@127.0.0.1:5432/postgres uv run --project . pytest -v` in a Postgres + pgvector environment before accepting M1.
- Note: H01's `.env.example` lists `Username=tyr_app` in `API_DB_URL`; when H04/H08 wire environment templates, `API_DB_URL` should use `tyr_api` with its provisioned password.

## Contract/dependency changes requested

- None (`harness/pyproject.toml`, `harness/uv.lock`, and shared contracts unchanged).

## Evidence paths

- `harness/tests/test_migrations.py`
- `harness/tests/test_seed.py`
- `harness/tests/test_store_retrieval.py`
- `harness/tests/test_memory_protocol.py`
- `harness/tests/test_postgres_integration.py`

## Next task that can start

- H03 (`harness` execution/LLM) and H04 (`api`) can proceed against the published H02 interfaces and unit suites, while final M1/Postgres acceptance gates must run once a PostgreSQL + pgvector instance is available.
