# 07 — Build and Pipeline

Four artifacts (shell+remotes, API image, harness image, database schema+seed), one repository,
one pipeline. Everything runs offline in a deterministic profile except the hosted deploy stage.

## 1. Toolchain and reproducibility

| Tool | Pin | Enforced by |
| --- | --- | --- |
| Node | 24.x | `engines` + `.nvmrc` |
| pnpm | 10.x | `packageManager` field, `--frozen-lockfile` |
| .NET SDK | 10.0.x | `global.json` with `rollForward: latestPatch` |
| Python | 3.13 | `.python-version` + `uv.lock` |
| uv | current | `uv sync --locked` |
| Postgres + pgvector | `pgvector/pgvector:0.8.7-pg17` | same tag in CI service and Compose |
| Base images | digest-pinned, `linux/amd64` | Dockerfile `FROM image@sha256:...` |

Rules: no `latest` tags, no unpinned global CLI installs, no network access inside unit tests.

## 2. Build topology

```mermaid
flowchart LR
  subgraph src["web/"]
    S[shell] --> SA["dist/shell"]
    AS[assistant] --> ASA["dist/remotes/assistant/"]
    CA[catalog] --> CAA["dist/remotes/catalog/"]
  end
  SA --> ST["static bundle<br/>(shell + manifest + versioned remotes)"]
  ASA --> ST
  CAA --> ST
  API["api/"] --> IMG1["tyr-api image"]
  HAR["harness/"] --> IMG2["tyr-harness image"]
  DB["db/"] --> MIG["migrations + seed<br/>(no artifact, applied by job)"]
```

- Each Angular project builds independently (`ng build shell`, `ng build assistant`,
  `ng build catalog`) so a remote can be released alone.
- Both images build `--platform=linux/amd64` (required by Cloudflare Containers), run as a
  non-root user, expose one port, and declare a `HEALTHCHECK` that matches the Compose probe.
  Image size is a latency input: cold start is image-pull sensitive, so the API image targets
  the `aspnet` runtime stage only and the harness image excludes build tooling.
- After builds, `scripts/assemble_remotes.mjs` copies each remote to
  `dist/remotes/<name>/<semver>/`, computes SRI hashes, and writes `dist/remotes/manifest.json`.
  The remote version comes from `projects/<name>/package.json`; the script refuses to overwrite
  an existing version directory in the published bucket, which makes a version immutable by
  construction.
- The static bundle is the Worker's assets directory: shell at `/`, remotes under `/remotes/...`.
  One deploy publishes shell and remotes together; the manifest decides which remote versions the
  shell loads.

## 3. Pipeline stages

```yaml
# .github/workflows/ci.yml (shape, not a complete file)
on:
  pull_request:
  push: { branches: [main] }

concurrency: { group: ci-${{ github.ref }}, cancel-in-progress: true }

jobs:
  web:
    steps:
      - actions/checkout
      - setup node 24 + pnpm (cache: pnpm store)
      - pnpm install --frozen-lockfile
      - pnpm -r lint
      - pnpm -r test            # component tests, no browser download for unit level
      - pnpm build:all          # fails on bundle budget breach
      - node scripts/assemble_remotes.mjs
      - upload-artifact: dist/

  api:
    steps:
      - setup-dotnet 10 + cache: nuget
      - dotnet build -c Release --no-restore
      - dotnet test -c Release --no-build
      - dotnet publish -c Release -o out
      - docker build -f deploy/api.Dockerfile -t tyr-api:${GITHUB_SHA}
      - trivy image --exit-code 1 --severity HIGH,CRITICAL tyr-api:${GITHUB_SHA}

  harness:
    services: { postgres: pgvector/pgvector:0.8.7-pg17 }
    steps:
      - setup python 3.13 + uv (cache)
      - uv sync --locked
      - uv run ruff check . && uv run ruff format --check .
      - uv run pytest -q --cov=app --cov-fail-under=80
      - docker build -f deploy/harness.Dockerfile -t tyr-harness:${GITHUB_SHA}

  db:
    services: { postgres: pgvector/pgvector:0.8.7-pg17 }
    needs: [harness]
    steps:
      - run migrations from empty database
      - run seed twice; assert second run is a no-op (checksum)
      - run seed assertions ($19.99 / $20.00 / out-of-stock present)
      - assert `sessions`, `turns`, `preferences` untouched by seed

  openapi-drift:
    needs: [api, web]
    steps:
      - boot API container, fetch /api/openapi/v1.json
      - npx openapi-typescript → compare with web/projects/shared/api-types.ts
      - fail on diff (regenerate locally with `pnpm gen:api`)

  e2e:
    needs: [web, api, harness, db]
    steps:
      - docker compose -f deploy/compose.yaml up --build --wait
      - MODEL_PROVIDER=deterministic ./scripts/smoke.sh
      - pnpm exec playwright test   # full interview walkthrough
      - docker compose down -v
```

Every job is required for merge. The whole pipeline targets < 10 minutes with warm caches.

## 4. Pipeline (promotion)

Only `main` deploys. There is no long-lived staging environment; the demo has one hosted target,
and a broken main is fixed forward or rolled back through the remote manifest.

```yaml
  deploy:
    if: github.ref == 'refs/heads/main'
    needs: [web, api, harness, db, openapi-drift, e2e]
    environment: production
    steps:
      - apply migrations to the target database   # one-shot job, direct connection
      - apply seed if checksum changed            # idempotent
      - seed embeddings for the active model_id   # skip when checksum unchanged
      - wrangler containers push tyr-api / tyr-harness (tag = git sha)
      - wrangler deploy                            # worker, assets, container bindings
      - ./scripts/smoke.sh "$PUBLIC_URL"           # same script as local
      - record deploy metadata (sha, manifest versions, image tags) in the run summary
```

Order matters and is a rule, not a preference:

1. **Schema before images.** A new image must never start against an older schema.
2. **Seed before smoke.** A smoke test that hits a half-seeded catalog produces a false failure.
3. **Images before Worker.** The Worker's container bindings reference the image tag being
   deployed; publishing the Worker first would route traffic to a missing image.
4. **Smoke before announcing.** A failed smoke leaves the previous Worker version live; the job
   fails and the rollback section applies.

Secrets (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `DB_URL`, `VISITOR_COOKIE_KEY`,
`MODEL_API_KEY`, `HARNESS_TOKEN`) live in GitHub Environment secrets and are never echoed.
A guard step fails the job if any secret appears in the build output.

## 5. Publishing and versioning

| Artifact | Version scheme | Where it lives | Rollback |
| --- | --- | --- | --- |
| Shell + remotes | shell semver (build metadata = sha); remotes semver in path | Worker static assets | `wrangler rollback` for the shell; manifest repoint for a remote |
| API image | `YYYYMMDD-<sha7>` | Cloudflare container registry | Re-deploy previous tag |
| Harness image | `YYYYMMDD-<sha7>` | Cloudflare container registry | Re-deploy previous tag |
| Schema | integer `NNNN` | `db/migrations` (Git) | Forward-fix only; no down migrations |
| Seed | checksum of seed files | `seed_versions` | Re-run seed from the previous Git commit |

Remote version immutability: `assemble_remotes.mjs` fails if `dist/remotes/<name>/<version>/`
already contains different bytes. Fixing a remote bug means a patch version, never an in-place
overwrite — otherwise a cached client and a fresh client would run different code under one
version string.

## 6. Local developer loop

```bash
# full stack, deterministic profile (no provider key needed)
docker compose -f deploy/compose.yaml up --build --wait
./scripts/smoke.sh http://localhost:8080

# fast loops
pnpm --filter shell start                 # Angular dev server, proxies /api to :5280
dotnet run --project api/Tyr.Api          # API on :5280
uv run --project harness uvicorn app.main:app --reload --port 8080
```

Dev-mode conveniences that must not leak into the deploy path: API CORS to the Angular dev
server (off when `ASPNETCORE_ENVIRONMENT != Development`), and a `DEV_MODEL_PROVIDER` that
returns canned answers only when explicitly set.

## 7. Pre-merge checklist (enforced by CI, repeated here for reviewers)

- [ ] No secrets, connection strings, or account IDs in the diff.
- [ ] Migrations are additive and apply cleanly to a database migrated from `0001`.
- [ ] Seed change includes the $20-boundary fixture assertion.
- [ ] OpenAPI-generated types regenerated; no drift.
- [ ] Bundle budgets respected; no new dependency over 30 KB gzip without a note in the PR.
- [ ] New log event names added to the closed vocabulary in [02 §4](02-architecture.md#4-request-identity-and-tracing).
- [ ] If a remote version changed, the manifest diff is in the PR.
