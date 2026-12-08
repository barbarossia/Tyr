# 06 — Data and Cache

One Postgres database serves both environments and both services. The harness owns writes;
the API owns catalog reads; the schema is the contract between them.

## 1. Schema overview

```mermaid
erDiagram
  visitors ||--o{ sessions : "owns"
  visitors ||--o{ preferences : "has"
  sessions ||--o{ turns : "contains"
  sessions ||--o{ checkpoints : "pins"
  sessions ||--o{ retrieval_events : "records"
  products ||--o{ product_embeddings : "indexed as"
  policy_documents ||--o{ policy_passages : "splits into"
  policy_passages ||--o{ policy_passage_embeddings : "indexed as"
  embedding_models ||--o{ product_embeddings : "vectors"
  embedding_models ||--o{ policy_passage_embeddings : "vectors"
```

Two roles: `tyr_app` (read/write on every table in `tyr` plus sequence usage, used only by the
harness) and `tyr_api` (`SELECT` on every table in `tyr` plus `INSERT/UPDATE` on `visitors`,
used only by the API). The API's single write is the visitor row created when the cookie is
minted; it never writes conversation state. Migration `0002_roles_and_indexes.sql` creates the
roles as `NOLOGIN` if absent and applies these schema/table/sequence privileges. Runtime login
credentials are never committed; `harness/app/db/roles.py` provisions `LOGIN` passwords from
externally supplied environment variables (`TYR_APP_PASSWORD`, `TYR_API_PASSWORD`) via an
administrative connection (`DB_ADMIN_URL` or `DB_URL`).

## 2. DDL

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS tyr;

CREATE TABLE tyr.schema_migrations (
  version     integer PRIMARY KEY,
  name        text NOT NULL,
  applied_at  timestamptz NOT NULL DEFAULT now(),
  checksum    text NOT NULL
);

-- ---------- identity ----------
CREATE TABLE tyr.visitors (
  visitor_id   uuid PRIMARY KEY,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------- conversation ----------
CREATE TABLE tyr.sessions (
  session_id        uuid PRIMARY KEY,
  visitor_id        uuid NOT NULL REFERENCES tyr.visitors(visitor_id),
  status            text NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed')),
  revision          integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sessions_by_visitor ON tyr.sessions (visitor_id, updated_at DESC);

CREATE TABLE tyr.turns (
  session_id    uuid NOT NULL REFERENCES tyr.sessions(session_id) ON DELETE CASCADE,
  turn_id       uuid NOT NULL,
  seq           integer NOT NULL CHECK (seq > 0),
  user_text     text NOT NULL,
  result        jsonb NOT NULL,           -- complete successful assistant result for exact replay
  request_id    uuid NOT NULL,
  request_hash  text NOT NULL,           -- sha256(message) for turn_id reuse detection
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, turn_id),
  UNIQUE (session_id, seq)
);
CREATE INDEX turns_by_session_seq ON tyr.turns (session_id, seq);

CREATE TABLE tyr.checkpoints (
  session_id       uuid PRIMARY KEY REFERENCES tyr.sessions(session_id) ON DELETE CASCADE,
  skill            text NOT NULL,
  workflow_version text NOT NULL,
  state            text NOT NULL CHECK (state IN ('idle','collecting','answering')),
  fields           jsonb NOT NULL DEFAULT '{}'::jsonb,
  pending_question text,
  updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tyr.preferences (
  visitor_id uuid NOT NULL REFERENCES tyr.visitors(visitor_id),
  key        text NOT NULL CHECK (key IN ('preferredSpecies','preferredCategory','preferredBudgetCents')),
  value      jsonb NOT NULL,
  source     text NOT NULL DEFAULT 'explicit' CHECK (source = 'explicit'),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (visitor_id, key)
);

CREATE TABLE tyr.retrieval_events (
  event_id      bigserial PRIMARY KEY,
  request_id    uuid NOT NULL,
  session_id    uuid NOT NULL,
  turn_id       uuid NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('product','policy')),
  filters       jsonb NOT NULL DEFAULT '{}'::jsonb,
  evidence_ids  text[] NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (session_id, turn_id) REFERENCES tyr.turns(session_id, turn_id) ON DELETE CASCADE
);
CREATE INDEX retrieval_by_turn ON tyr.retrieval_events (session_id, turn_id);

-- ---------- catalog and policy ----------
CREATE TABLE tyr.products (
  product_id   text PRIMARY KEY,
  name         text NOT NULL,
  species      text[] NOT NULL CHECK (cardinality(species) > 0 AND species <@ ARRAY['cat','dog','bird','fish','small-pet']),
  category     text NOT NULL CHECK (category IN ('toy','food','bed','litter','grooming','travel')),
  kind         text NOT NULL DEFAULT 'product' CHECK (kind IN ('product','service')),
  price_cents  integer NOT NULL CHECK (price_cents > 0),
  currency     text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
  in_stock     boolean NOT NULL DEFAULT true,
  summary      text NOT NULL,
  image_alt    text NOT NULL,
  attributes   jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX products_eligibility ON tyr.products (category, price_cents) INCLUDE (species, in_stock, kind);

CREATE TABLE tyr.policy_documents (
  doc_id     text PRIMARY KEY,
  title      text NOT NULL,
  topic      text NOT NULL CHECK (topic IN ('returns','shipping','food','grooming')),
  version    text NOT NULL
);

CREATE TABLE tyr.policy_passages (
  passage_id text PRIMARY KEY,
  doc_id     text NOT NULL REFERENCES tyr.policy_documents(doc_id),
  ord        integer NOT NULL,
  heading    text NOT NULL,
  body       text NOT NULL,
  UNIQUE (doc_id, ord)
);

-- ---------- embeddings ----------
CREATE TABLE tyr.embedding_models (
  model_id   text PRIMARY KEY,          -- 'text-embedding-3-small', 'deterministic-v1'
  provider   text NOT NULL,
  dimension  integer NOT NULL CHECK (dimension = 1536),
  metric     text NOT NULL DEFAULT 'cosine' CHECK (metric = 'cosine')
);

CREATE TABLE tyr.product_embeddings (
  product_id text NOT NULL REFERENCES tyr.products(product_id) ON DELETE CASCADE,
  model_id   text NOT NULL REFERENCES tyr.embedding_models(model_id),
  embedding  vector(1536) NOT NULL,
  PRIMARY KEY (product_id, model_id)
);

CREATE TABLE tyr.policy_passage_embeddings (
  passage_id text NOT NULL REFERENCES tyr.policy_passages(passage_id) ON DELETE CASCADE,
  model_id   text NOT NULL REFERENCES tyr.embedding_models(model_id),
  embedding  vector(1536) NOT NULL,
  PRIMARY KEY (passage_id, model_id)
);

CREATE TABLE tyr.seed_versions (
  id          integer PRIMARY KEY,
  checksum    text NOT NULL,
  applied_at  timestamptz NOT NULL DEFAULT now()
);
```

The table definition above reflects `0001_init.sql` together with `0002_roles_and_indexes.sql`
(which adds `turns_by_session_seq`, `retrieval_by_turn`, and the `tyr_app`/`tyr_api` privilege
grants): one `turns` row contains the shopper input and complete assistant result; the snapshot
layer expands it into two messages. The `migrate` runner bootstraps `schema_migrations` before
applying migration files. Preserve `0001_init.sql`; corrections use subsequent numbered
migrations.

`turns.request_hash` distinguishes a retry of the same normalized message (return the stored
result) from reuse of the same `turnId` with different content (409 `turn_id_reused`).
`products.kind` distinguishes physical products from fictional services; `in_stock` means
available for either. Cart persistence is client-side and stores item IDs/quantities only.

## 3. Invariants the schema enforces

| Invariant | Mechanism |
| --- | --- |
| At most one current checkpoint per session | `checkpoints.session_id` primary key |
| One complete result per turn | `PRIMARY KEY (session_id, turn_id)` |
| Ordered transcript with no gaps | `UNIQUE (session_id, seq)` |
| Preferences are visitor-scoped and explicit-only | `PRIMARY KEY (visitor_id, key)`, `CHECK (source = 'explicit')` |
| Only supported preference keys | `CHECK` on `key` |
| One embedding per item per model | Composite PK on both embedding tables |
| Catalog values are valid | `CHECK` constraints on species, category, price |

Writes that need cross-table atomicity (turn + checkpoint + retrieval events + revision bump)
run in one transaction; no single-row update is done "best effort".

## 4. Vector index policy

- **Model and dimension are recorded, not assumed.** `embedding_models` holds the model ID,
  dimension, and metric. Startup/readiness checks that the configured `model_id` row exists
  with `dimension = 1536` and `metric = 'cosine'`, that `schema_migrations` and
  `seed_versions` are populated, and that both `products` and `policy_passages` are non-empty
  with zero missing embeddings for the active `model_id`; any mismatch fails readiness instead
  of silently degrading recall.
- **One index per corpus per model.** Indexes are partial on `model_id` and named with a
  normalized model slug (for example `_text_embedding_3_small` or `_deterministic_v1`) so
  re-indexing a new model can run alongside the old one:

```sql
CREATE INDEX IF NOT EXISTS product_embeddings_hnsw_text_embedding_3_small
  ON tyr.product_embeddings USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64)
  WHERE model_id = 'text-embedding-3-small';

CREATE INDEX IF NOT EXISTS policy_embeddings_hnsw_text_embedding_3_small
  ON tyr.policy_passage_embeddings USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64)
  WHERE model_id = 'text-embedding-3-small';
```

The two statements above show the hosted model. The seed job creates the equivalent partial
index for whichever `model_id` it just loaded (including `deterministic-v1`), so the policy
corpus is indexed in both profiles and an index is never left pointing at a model with no rows.

- **Catalog ranking is exact over the eligible set** ([05 §5](05-harness-llm-rag.md#5-retrieval-and-ranking)).
  At demo scale (≤ 500 products) that is a sub-millisecond sort and is strictly more correct than
  an approximate index. The HNSW index above exists for the policy corpus and as the documented
  escalation path if the catalog grows.
- **Escalation path, written down now:** if eligible rows exceed 5,000, rank through the index
  with `SET LOCAL hnsw.iterative_scan = strict_order` and `hnsw.max_scan_tuples = 40000`, keeping
  the eligibility CTE as a materialized subquery. Thresholds live in one settings module.
- **HNSW vs IVFFlat:** HNSW chosen because it needs no training data and the demo seeds after
  index creation; IVFFlat would need a "create index after data" step and provide worse
  speed/recall at this size.
- **Seeding order:** insert rows → generate embeddings → create HNSW indexes. Creating an index
  over a populated table avoids the empty-graph rebuild and keeps seed time bounded.
- **Provider-pinned version:** Compose uses `pgvector/pgvector:0.8.7-pg17`; Supabase decides its
  own extension version, so migration `0001` records `SELECT extversion` into the startup check
  and M1 verifies it. The DDL uses only features present since 0.7 (`vector`, HNSW, `halfvec`);
  if Supabase ships an older build, the startup check fails loudly instead of degrading recall.

## 5. Migrations and seed

### Migrations

- Plain SQL files: `db/migrations/0001_init.sql`, `0002_roles_and_indexes.sql`, ordered
  numerically by prefix, immutable once merged.
- The runner in `harness/app/db/migrate.py` validates ordered numeric prefixes without
  duplicate versions, applies pending files inside a transaction under an advisory lock,
  records `version`, `name`, `checksum`, and refuses to start if a previously applied file's
  checksum changed.
- **Nothing migrates on application startup in the hosted environment.** Migrations run as a
  one-shot job from CI against the target database before the container image is promoted
  ([07 §4](07-build-pipeline.md#4-pipeline-promotion)). In Compose, a `migrate` service runs once and gates
  the API's readiness.
- Adding a column: additive only, with a default. Dropping a column requires a two-release
  sequence (stop writing, then drop) so a rollback of the app image still works.

### Seed

`db/seed/` contains two corpus files:

| File | Content |
| --- | --- |
| `products.json` | 24 catalog entries (22 physical products and 2 fictional services) across species/category, including the boundary set required by [01](01-overview.md#reviewer-walkthrough--mechanism) |
| `policies.json` | 4 documents, 11 passages with stable `passage_id` values across `returns`, `shipping`, `food`, and `grooming` |

Seed rules:

1. **Idempotent upsert by primary key**, driven by a SHA-256 checksum of `products.json`,
   `policies.json`, and the active `model_id` stored in `seed_versions`. Re-running with an
   unchanged checksum is a no-op (and is what CI asserts).
2. **Deterministic IDs.** `prod_pounce_mouse`, `prod_felt_ball`, `prod_puzzle_box`,
   `prod_cat_wand`, `prod_sold_out_mouse`, `prod_nail_trim`, `pol_returns_60d`. Tests
   reference these strings; changing one is a deliberate test update.
3. **The $20 boundary is data, not code.** The seed must contain `$19.99`, `$20.00`, `$21.00`,
   and one `in_stock = false` item in the cat/toy slice, so both comparator modes are testable
   (`exclusive` includes 19.99 and excludes 20.00; `inclusive` includes 20.00). A seed test
   asserts this.
4. **Embeddings are generated, not committed.** `harness/app/db/seed.py` reads the configured
   provider (hosted or deterministic), writes rows for the active `model_id`, records the model
   in `embedding_models` first, and creates the partial HNSW indexes for that `model_id`.
5. **Seed never touches `visitors`, `sessions`, `turns`, `checkpoints`, `preferences`, or
   `retrieval_events`.**

### Volume expectations

| Table | Rows at demo scale |
| --- | --- |
| products | 24 |
| policy_passages | 11 |
| product_embeddings | 24 × models |
| sessions / turns | tens per interview, thousands per month |
| retrieval_events | 2 rows per turn |

Total database footprint well under 50 MB including indexes, against the Supabase Free plan's
**500 MB per project** and **5 GB monthly egress**. The Free-plan risks are not storage: the
project **pauses after 7 days of low activity**, and the direct connection is **IPv6-only**,
which is why the application uses the IPv4 shared pooler ([§7](#7-connection-and-pooling-configuration)).
Both are handled in the runbook ([08 §6](08-deployment.md#6-operations-runbook)).

## 6. Caching

Cache nothing that a correctness rule depends on.

| Layer | Cached | TTL / invalidation | Why safe |
| --- | --- | --- | --- |
| CDN — remote bundles | `/remotes/<name>/<version>/*` | 1 year, `immutable` | Version is in the path; content never changes under a version |
| CDN — manifest | `/remotes/manifest.json` | 60 s, `stale-while-revalidate=300` | Rollback takes effect within a minute |
| Edge/API — catalog | `GET /api/v1/catalog/products*` | 60 s + strong `ETag(seed_version + query)`; `If-None-Match` → 304 | Catalog is immutable between seeds |
| Edge/API — skills | `GET /api/v1/skills` | 300 s + `ETag(registry_checksum)` | Changes only on deploy |
| API — session/turn/preferences | **not cached** | `Cache-Control: no-store` | Correctness; also keeps other visitors out of shared caches |
| Harness — skill registry | process memory, loaded once | reload on deploy | immutable input |
| Harness — prompt templates | process memory | reload on deploy | immutable input |
| Harness — embeddings of query text | LRU, 2,048 entries, key `(model_id, sha256(text))` | evict by LRU | pure function of text |
| Harness — eligible catalog slice | **not cached** | — | price/stock must reflect the row now; cost is one indexed query |
| DB — connections | pool: harness 5, API reader 3 per container | — | keeps connection count under Supabase pooler limits |

Explicitly rejected: caching the assembled prompt or the model response. A cached answer would
break "citations limited to evidence retrieved this turn" the first time two shoppers ask the
same question with different sessions.

**Invalidation story in one line:** catalog and skills invalidate by seed/deploy checksum; assets
invalidate by path version; nothing else is allowed to go stale.

## 7. Connection and pooling configuration

- Hosted: Supabase **session pooler** (IPv4-compatible), `sslmode=require`. Session pooling keeps
  prepared statements usable, which both `asyncpg` and `Npgsql` rely on.
- If the transaction pooler is ever used instead, the harness must set
  `statement_cache_size=0` and the API must disable prepared statements; this is recorded because
  it is the most common failure mode when switching pooler modes.
- `command_timeout` 5 s (harness), `Timeout` 5 s (API), pool acquisition timeout 2 s. A slow
  query should surface as a 503, not as a hung request.
- Read replicas are not used; the demo's read volume does not justify the consistency risk.
