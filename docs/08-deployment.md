# 08 — Deployment

Two environments, one set of migrations and seed data. The hosted demo is a single public URL;
the local demo is `docker compose up --build --wait`.

## 1. Topology

| Piece | Hosted | Local |
| --- | --- | --- |
| Shell + remotes | Worker static assets, same origin as API | nginx container serving the built bundle |
| Edge routing | `tyr-edge` Worker: `/api/*` → API container, else assets | nginx `location /api/` → `api:5280` |
| API | Cloudflare Container `tyr-api` | `api` service |
| Harness | Cloudflare Container `tyr-harness`, no public route | `harness` service, internal network only |
| Database | Supabase Postgres 17 + pgvector, session pooler | `db` service, `pgvector/pgvector:0.8.7-pg17`, named volume |
| Secrets | Worker/container secrets | `.env` file, `.env.example` committed |

## 2. Cloudflare wiring

```jsonc
// deploy/wrangler.jsonc — shape; verify key names against the pinned wrangler version at M0
{
  "name": "tyr-edge",
  "main": "deploy/worker.ts",
  "compatibility_date": "2026-11-01",
  "assets": {
    "directory": "./dist",
    "binding": "ASSETS",
    "not_found_handling": "single-page-application",
    "run_worker_first": ["/api/*"]
  },
  "containers": [
    { "class_name": "ApiContainer",     "image": "tyr-api:<sha>",     "instance_type": "basic", "max_instances": 1 },
    { "class_name": "HarnessContainer", "image": "tyr-harness:<sha>", "instance_type": "basic", "max_instances": 1 }
  ],
  "observability": { "enabled": true },
  // Wrangler needs three matching pieces per container: the containers[] entry above,
  // a durable_objects binding, and an exports entry with type "durable-object".
  "vars": {
    "PUBLIC_ORIGIN": "https://tyr.example",
    "HARNESS_INTERNAL_URL": "http://harness.internal:8080"
  }
}
```

Worker behaviour:

1. Mint or reuse `X-Request-Id`; attach `X-Forwarded-For`.
2. If `pathname` starts with `/api/` → `env.ApiContainer.get(id).fetch(request)` with the same
   method, headers, and body. Never buffer the body.
3. Otherwise serve from `ASSETS`. The SPA fallback handles `/chat` and `/catalog/:id`.
4. Route `/api/` before the SPA fallback (`run_worker_first`), otherwise a deep link like
   `/api/healthz` would return `index.html`. This ordering is an acceptance-relevant detail:
   assert it with a smoke test on both `/api/healthz` and `/chat`.

Private harness route: the API container's outbound HTTP client calls
`http://harness.internal:8080`. A container outbound intercept maps that hostname to the
`HarnessContainer` binding, so:

- DNS never resolves `harness.internal` publicly.
- The harness has no Worker route and no public hostname.
- The harness still requires `X-Harness-Token`, so a compromised API container is the only
  path — and it is the path that is supposed to exist.

**Egress is two classes, not one.** Cloudflare's outbound intercepts cover HTTP and HTTPS only,
and `enableInternet` defaults to `false`. Therefore:

| Traffic | Mechanism | Setting |
| --- | --- | --- |
| API → harness | `interceptOutboundHttp("harness.internal", …)` → `HarnessContainer` binding | no `enableInternet` needed |
| Harness → Supabase | direct TCP/TLS to the Supabase pooler | container must start with `enableInternet: true` |
| Harness → model provider | HTTPS | same `enableInternet: true` |

"Private" in this plan refers to the harness route, not to total isolation. Stating it this way
prevents a deployment that boots, passes `/api/healthz`, and then fails every turn with a
connection error.

Instance sizing: `basic` (1/4 vCPU, 1 GiB) for both, with `max_instances: 1` to keep the demo
cheap. Escalation: `standard-1` for the harness if the provider SDK's resident memory exceeds
~700 MiB or cold start exceeds 10 s. Containers sleep when idle; the first request after sleep
pays a cold start ([§6](#6-operations-runbook)).

Timeouts and limits to set explicitly (defaults are not a design):

| Setting | Value | Reason |
| --- | --- | --- |
| Worker → API response timeout | 30 s | Above the API's 23 s harness timeout + overhead |
| Harness turn deadline | 20 s | Bounded extraction, retrieval, generation, and one repair allowance |
| API → harness client timeout | 23 s | Leaves response overhead beyond the harness deadline |
| Harness request body limit | 8 KB | A turn is text |
| API request body limit | 2 KB | Reject oversized bodies before parsing |
| Container max instances | 1 each | Demo cost; the session is not instance-affine, so scaling out is safe later |

## 3. Secrets

| Secret | Consumer | Source |
| --- | --- | --- |
| `DB_URL` | harness (read/write), API (read-only role) | Supabase connection string, `sslmode=require` |
| `VISITOR_COOKIE_KEY` | API | 32 random bytes, base64; `wrangler secret put` |
| `HARNESS_TOKEN` | API + harness | 32 random bytes, base64 |
| `MODEL_API_KEY` | harness | provider console |
| `CHAT_MODEL`, `EMBEDDING_MODEL` | harness | non-secret vars, pinned |

Rules: no secret in `wrangler.jsonc`, no secret in the repository, no secret in a log line,
no secret in an error body. Rotation: cookie key rotates by adding a new key ID to the ring;
`HARNESS_TOKEN` rotates by deploying the harness with both accepted values, then the API.
`DB_URL` rotation follows Supabase's password reset and a redeploy.

## 4. Supabase

- **Plan:** Free to start. Ceilings that matter: **500 MB** database per project, **5 GB**
  monthly egress, and a project **pause after 7 days of low activity**. Only the pause can break
  an interview; storage and egress are far above this demo's usage (< 50 MB, a few MB per
  interview). A paused project returns connection errors, so the runbook checks it first.
- **Connection:** the direct connection is **IPv6-only** on Free. Use the shared session pooler
  (IPv4): `:5432` session mode, `:6543` transaction mode. This plan uses **session mode**, which
  supports prepared statements; if transaction mode is ever adopted, `asyncpg` needs
  `statement_cache_size=0` and `Npgsql` must disable prepared statements.
- **pgvector:** available on Supabase; `CREATE EXTENSION vector` runs in migration `0001`.
- **Migrations and seed:** applied by the CI deploy job with a direct connection, never by the
  containers at startup. This keeps container restarts side-effect free and makes a failed
  migration a failed deploy instead of a half-started service.
- **Backups:** Free plan has no point-in-time recovery. The demo's recovery story is "re-seed
  and restart", which is why seed is deterministic and idempotent.

## 5. Docker Compose

```yaml
# deploy/compose.yaml (abridged)
services:
  db:
    image: pgvector/pgvector:0.8.7-pg17
    environment: { POSTGRES_DB: tyr, POSTGRES_USER: tyr, POSTGRES_PASSWORD: tyr_local_only }
    volumes: [ "tyr-db:/var/lib/postgresql/data" ]
    healthcheck: { test: ["CMD-SHELL", "pg_isready -U tyr -d tyr"], interval: 2s, timeout: 2s, retries: 30 }

  migrate:
    build: { context: .., dockerfile: deploy/harness.Dockerfile }
    command: ["python", "-m", "app.db.migrate"]
    depends_on: { db: { condition: service_healthy } }
    restart: "no"

  seed:
    build: { context: .., dockerfile: deploy/harness.Dockerfile }
    command: ["python", "-m", "app.db.seed", "--embeddings"]
    environment: { MODEL_PROVIDER: deterministic }
    depends_on: { migrate: { condition: service_completed_successfully } }
    restart: "no"

  harness:
    build: { context: .., dockerfile: deploy/harness.Dockerfile }
    environment: { DB_URL: postgresql://tyr:tyr_local_only@db:5432/tyr, MODEL_PROVIDER: deterministic }
    depends_on: { seed: { condition: service_completed_successfully } }
    healthcheck: { test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://localhost:8080/internal/v1/healthz')"], interval: 3s, retries: 40 }

  api:
    build: { context: .., dockerfile: deploy/api.Dockerfile }
    environment: { DB_URL: postgresql://tyr_api:...@db:5432/tyr, HARNESS_INTERNAL_URL: http://harness:8080 }
    depends_on: { harness: { condition: service_healthy }, seed: { condition: service_completed_successfully } }
    healthcheck: { test: ["CMD", "curl", "-fsS", "http://localhost:5280/api/healthz"], interval: 3s, retries: 40 }

  web:
    build: { context: .., dockerfile: deploy/web.Dockerfile }
    ports: [ "8080:8080" ]
    depends_on: { api: { condition: service_healthy } }
    healthcheck: { test: ["CMD", "curl", "-fsS", "http://localhost:8080/healthz.html"], interval: 3s, retries: 40 }

volumes:
  tyr-db:
```

Startup contract (`docker compose up --build --wait` must succeed unattended):

1. `db` healthy via `pg_isready`.
2. `migrate` runs once, exits 0; a second start is a no-op.
3. `seed` runs, writes embeddings, exits 0; a second start is a no-op.
4. `harness` becomes healthy only after its DB pool and registry validation pass.
5. `api` becomes healthy only after `/api/healthz` responds (it does not depend on the harness
   for liveness, only for turns).
6. `web` serves the shell with `/api` proxied to `api`, so the browser sees one origin exactly as
   in production.

Restart test (acceptance A4/A6): `docker compose restart api harness` then
`GET /api/v1/sessions/{id}` returns the same pending question and
`SELECT count(*) FROM tyr.product_embeddings` is unchanged.

## 6. Operations runbook

**Before an interview (T-15 min).**

1. `curl -fsS $PUBLIC_URL/api/readyz` → expect `{ "status": "ok", "db": "ok", "harness": "ok" }`.
2. `./scripts/smoke.sh $PUBLIC_URL` → creates a session, sends one turn, asserts a citation and a
   price. Must pass on the deployed URL, not just locally.
3. Warm the path: send one throwaway turn, then close that session. This absorbs container cold
   start and provider connection setup.
4. Confirm the Supabase project is not paused (dashboard) and the catalog has the $20 fixtures:
   `GET /api/v1/catalog/products?species=cat&category=toy&maxPriceCents=2000&maxPriceMode=exclusive`
   returns ≥ 2 items, and the same call with `maxPriceMode=inclusive` also returns the $20.00 item.

**Cold start.** Containers sleep when idle. Cloudflare documents cold start "often in the 1–3
second range", but that excludes image pull and entrypoint work, so budget up to 15 s for the
first request after a long idle and measure it at M6. The turn still succeeds inside the 30 s
Worker budget. If measured cold start exceeds 20 s, raise the harness instance type before
raising the timeout.

**Rollback.**

| Symptom | Action |
| --- | --- |
| New shell breaks the page | `wrangler rollback` to the previous Worker version |
| One remote broken, shell fine | Repoint `manifest.json` to the previous remote version; redeploy assets |
| API image regression | Deploy the previous image tag; schema is additive so it still runs |
| Harness image regression | Same as API; checkpoints pinned to the old workflow version still resolve |
| Bad seed | Re-run seed from the previous commit (idempotent upsert by product/passage ID) |

**Incident checks.** `GET /api/readyz` (db, harness), Worker logs filtered by `requestId`, then
harness logs for the same ID. A 503 with `provider_unavailable` and no `turn.committed` event
means no state was written and the shopper can retry safely.

**Cost control.** Workers Paid ($5/mo) is required for Containers; containers bill per
vCPU-second and GiB-second only while awake (10 ms granularity), and charges stop when the
instance sleeps. With `max_instances: 1` and a demo-sized catalog, the monthly cost is the plan
fee plus a small amount of container time. Model cost is per interview: roughly 3–6 chat calls
and ≤ 10 embedding calls — cents at current small-model pricing. Confirm against provider
pricing at M6 rather than budgeting from this paragraph.

## 7. Deployment acceptance

- [ ] `/api/healthz`, `/chat`, and `/catalog/<id>` all resolve through the public URL.
- [ ] `GET /api/v1/sessions/{id}` for a session created before a container restart returns the same
      pending question and revision history.
- [ ] `harness.internal` has no public DNS record; a direct request to the harness hostname from
      outside fails.
- [ ] A turn produces one `requestId` visible in Worker, API, and harness logs.
- [ ] Two visitors in different browser profiles never see each other's sessions or preferences.
- [ ] The local Compose stack and the hosted stack return the same fields for the same turn in the
      deterministic profile.
