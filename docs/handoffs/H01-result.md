# H01 result — Buildable foundation

**Status:** Implementation is in progress; the full H01 exit criterion is not yet met.
**Base:** `3ac92e6df77d6721f487086676e82ad5732c8bbe` on
`feature/implement-shop-assistant`
**Authorization:** H00 followed by H01 on the current feature branch; no hosted deployment.

## Delivered so far

- Added the .NET 10 API host with validated settings, UUIDv7 request-ID generation/echo,
  liveness/readiness routes, and OpenAPI. Added the missing RFC 9457 problem helper required
  for the host to compile. Pinned `Microsoft.OpenApi` 2.7.5 because the initial 2.0.0 restore
  was rejected as vulnerable.
- Added the `shell`, `assistant`, and `catalog` Angular applications. The two remotes register
  `tyr-assistant` and `tyr-product-grid` Angular Elements and consume shared typed props.
- Set independent build outputs under `dist/angular/`; added a remote assembler that produces
  `dist/site/` and a localhost static server. Replaced root build/typecheck targets and removed
  the generated nested web manifests so the root pnpm lockfile remains authoritative.
- Added `.env.example` with placeholders and exported the FastAPI `app` for import/start checks.

## Validation

Passed:

- `pnpm install --frozen-lockfile`
- `pnpm run build:web` — all three Angular applications and remote assembly
- `pnpm run typecheck`
- `dotnet build api/Tyr.Api/Tyr.Api.csproj`
- `uv sync --project harness --frozen`
- From `harness`: `uv run --project . ruff check app`, `uv run --project . ruff format --check app`,
  and importing `app.main:app` with valid placeholder configuration
- Local frontend smoke check: assembled shell, both remote module assets, and `/healthz`
- Local API smoke check: `/api/healthz` returns a request ID and `/api/openapi/v1.json` is served

Not verified:

- FastAPI server startup and `/internal/v1/healthz`: startup attempted, but the configured local
  PostgreSQL endpoint refused the connection during pool initialization. Docker is unavailable
  in this environment. The existing `pnpm dev:db` fallback also fails before startup because
  `@electric-sql/pglite/vector` is not an exported module in the installed PGlite package. No
  database-backed startup or Compose check could be run.
- Full API/harness/database integration and browser interaction tests remain with later tasks.

## Local commands

Frontend:

```powershell
pnpm install --frozen-lockfile
pnpm build
pnpm start
```

The site is served at `http://127.0.0.1:4173`; `PORT` may override the port. The API reads
configuration from process environment variables (the .NET host does not load `.env` itself).
Set `API_DB_URL`, `HARNESS_INTERNAL_URL`, `HARNESS_TOKEN`, `VISITOR_COOKIE_KEY`, and
`PUBLIC_ORIGIN` from `.env.example`, then run:

```powershell
pnpm dev:api
```

Run the harness from its project directory after a database is available:

```powershell
Push-Location harness
uv sync --frozen
uv run --project . uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

## Remaining acceptance gap

H01's clean locked builds, .NET build, Python lint/import, and three Angular builds are
verified. The harness server startup criterion remains pending because its required database
was unavailable; do not mark H01 accepted until startup is verified against a usable local
database. Docker-based checks and hosted deployment are not claimed.
