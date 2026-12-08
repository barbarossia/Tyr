# Wave 2 Review Fixes Result (`R01`–`R10`)

- **Task:** Fix reviewed Tyr implementation defects `R01`–`R10` and add regression coverage
- **Base SHA:** `be04eb07936043035cdb138d4098cb1b8410c276` (review/planning commit over reviewed code `ece4e67c11f309fb61e6792ce154ad87f6f93598`)
- **Code/Test Commit SHA:** `fe1b7b0ba89596248fecf812516cfc4cf11e24f0`
- **Branch:** `feature/implement-shop-assistant`
- **Status:** `partial` (all offline fixes, builds, and regression tests pass; live PostgreSQL/pgvector verification remains `BLOCKED` because Docker and native PostgreSQL are unavailable in this environment)

## Changed files

- `.env.example`
- `api/Tyr.Api/HarnessClient.cs`
- `api/Tyr.Api/Program.cs`
- `api/Tyr.Api/ReadModel.cs`
- `api/Tyr.Api.Tests/Tyr.Api.Tests.csproj`
- `api/Tyr.Api.Tests/HarnessClientTests.cs`
- `api/Tyr.Api.Tests/ReadModelTests.cs`
- `harness/app/main.py`
- `harness/app/models.py`
- `harness/app/providers.py`
- `harness/app/skills.py`
- `harness/app/turn.py`
- `harness/skills/product-finder.yaml`
- `harness/tests/conftest.py`
- `harness/tests/test_postgres_integration.py`
- `harness/tests/test_review_regressions.py`
- `scripts/test-web.mjs`
- `scripts/test-web.test.mjs`
- `web/projects/catalog/src/app/app.css`
- `web/projects/catalog/src/app/app.html`
- `web/projects/catalog/src/app/app.spec.ts`
- `web/projects/catalog/src/app/app.ts`
- `docs/README.md`
- `docs/11-revised-implementation-plan.md`
- `docs/handoffs/copilot-review-fixes-result.md`

## Finding outcomes (`R01`–`R10`)

| ID | Status | Summary of fix | Regression test reference |
| --- | --- | --- | --- |
| R01 | Fixed (offline verified; live-DB lifespan blocked) | Quoted flow-mapping `question` values in `harness/skills/product-finder.yaml`; hardened `Registry` validation in `harness/app/skills.py`; reordered `lifespan` and added `try/except` cleanup in `harness/app/main.py` so `pool` and `providers` close on startup failure. | `harness/tests/test_review_regressions.py::test_r01_packaged_manifests_parse_and_validate`, `test_r01_lifespan_closes_resources_when_startup_fails`, `test_r01_lifespan_closes_pool_and_providers_when_late_startup_fails` |
| R02 | Fixed | Replaced permissive `EXPLICIT_SAVE` checks with `classify_memory_intent` / `has_affirmative_save_consent` in `harness/app/providers.py` (ignoring quoted spans, meta-questions, negated save phrasing, and forget/clear phrasing) and handled non-saving refusals cleanly in `harness/app/turn.py`. | `harness/tests/test_review_regressions.py::test_r02_negative_quoted_and_clear_wording_do_not_trigger_save_consent`, `test_r02_negated_save_does_not_write_preferences_or_confirm_saving`, `test_r02_affirmative_consent_sets_save_preference`, `test_r02_hosted_extract_guard_blocks_negated_consent` |
| R03 | Fixed | Added `TurnBudget` (20 s deadline, max 2 primary chat calls, max 1 repair call total, max 2 embedding calls) in `harness/app/providers.py` and `asyncio.timeout(budget.remaining_seconds())` around provider/retrieval work in `TurnService.handle` before the commit transaction. | `harness/tests/test_review_regressions.py::test_r03_shared_per_turn_repair_allowance_limits_total_chat_calls`, `test_r03_turn_deadline_cancels_slow_provider_without_committing` |
| R04 | Fixed (SQL verified; live DB execution blocked) | Parenthesized `key||': '||(value#>>'{}')` in `ReadModel.PreferencesSql` (`api/Tyr.Api/ReadModel.cs`) and changed `.env.example` `API_DB_URL` username to `tyr_api` with its own placeholder. | `api/Tyr.Api.Tests/ReadModelTests.cs::PreferencesSql_ParenthesizesJsonExtractionBeforeConcatenation`; live execution added in `harness/tests/test_postgres_integration.py::test_postgres_runtime_role_privileges` (blocked without DB) |
| R05 | Fixed | Added `category_from_preference` and `budget_from_preference` to `Constraints` (`harness/app/models.py`), made saved `preferredBudgetCents` set `budget_inclusive = True`, reconciled inherited defaults against current `preferences` before applying explicit overrides, and preserved historical transcripts (`harness/app/turn.py`). | `harness/tests/test_review_regressions.py::test_r05_saved_budget_is_inclusive_and_cleared_defaults_do_not_persist`, `test_r05_explicit_shopper_constraint_survives_when_preferences_are_empty` |
| R06 | Fixed | Hardened `validate_generation` in `harness/app/turn.py` to reject unsupported medical/cure/warranty/insurance/legal/booking claims and ungrounded policy durations/prices, and persisted `tyr.retrieval_events` from `retrieved_evidence` even when citations are rejected. | `harness/tests/test_review_regressions.py::test_r06_unsupported_medical_or_warranty_claims_are_rejected`, `test_r06_retrieval_audit_retains_all_retrieved_ids_when_citations_are_rejected` |
| R07 | Fixed | Extracted `HarnessCircuitBreaker` as a singleton service injected into transient `HarnessClient` (`api/Tyr.Api/HarnessClient.cs`, `Program.cs`), enforcing 5-failure circuit opening across separate request scopes with `Retry-After: 5` and zero automatic turn-write retries. | `api/Tyr.Api.Tests/HarnessClientTests.cs::CircuitBreaker_SharesStateAcrossSeparateRequestResolutions_AndNeverRetriesTurns` |
| R08 | Fixed | Updated `scripts/test-web.mjs` so default runs execute projects with spec files (`assistant`, `catalog`) and explicitly log skipping `shell` (assigned to H07), while explicit project arguments remain strict. | `scripts/test-web.test.mjs` |
| R09 | Fixed (guard verified; live DB blocked) | Removed `DB_URL` fallback from `harness/tests/conftest.py`, required `TYR_TEST_DB_URL` on a disposable cluster, rejected equality with `DB_URL` and non-local hosts without opt-in, and made configured-but-unreachable test servers (or `TYR_REQUIRE_DB_TESTS=1` unset) fail rather than skip. | `harness/tests/test_review_regressions.py::test_r09_test_db_guard_ignores_app_db_url_and_fails_unreachable_test_db` |
| R10 | Fixed | Removed duplicate remote-local filtering UI and state from `web/projects/catalog/src/app/app.{ts,html,css}` so the catalog remote renders all shell-supplied `products` and retains cards, details, service labels, quantity clamping, and `TyrEvents`. | `web/projects/catalog/src/app/app.spec.ts::renders all shell-supplied catalog items without local filtering controls` |

## Validation commands and results

- `harness/` — `uv run --locked ruff check app tests`: **passed**
- `harness/` — `uv run --locked ruff format --check app tests`: **passed** (21 files formatted)
- `harness/` — `uv run --locked pytest -q`: **45 passed, 5 skipped** (unit, protocol, and R01/R02/R03/R05/R06/R09 regression tests passed; 5 live PostgreSQL/pgvector tests skipped because `TYR_TEST_DB_URL` is unset in this DB-less environment)
- Repo root — `dotnet build api/Tyr.Api/Tyr.Api.csproj`: **passed** (0 warnings, 0 errors)
- Repo root — `dotnet test api/Tyr.Api.Tests/Tyr.Api.Tests.csproj`: **passed** (2 passed: `HarnessClientTests`, `ReadModelTests`)
- Repo root — `node --test scripts/test-web.test.mjs`: **passed** (1 passed)
- Repo root — `node scripts/test-web.mjs`: **passed** (`shell` explicitly skipped as unassigned pending H07; `assistant` 8 passed; `catalog` 10 passed)
- Repo root — `node scripts/test-web.mjs assistant catalog`: **passed** (`assistant` 8 passed; `catalog` 10 passed)
- Repo root — `node scripts/build-web.mjs`: **passed** (`shell`, `assistant`, `catalog` production builds + `dist/site` assembly)
- Repo root — `node scripts/build-web.mjs --typecheck`: **passed** (all 3 Angular dev compilations)

## Blocked / skipped checks

- **Live PostgreSQL + pgvector checks (`BLOCKED`):** Docker and native PostgreSQL are unavailable in this environment, so the 5 live PostgreSQL tests (`test_postgres_memory_satisfies_memory_protocol` and `harness/tests/test_postgres_integration.py`, including runtime execution of `ReadModel.PreferencesSql` under `tyr_api`) skipped with `TYR_TEST_DB_URL` unset, and live `uvicorn` lifespan startup against Postgres was not executed. Do not claim backend/database acceptance until those 5 tests pass against a disposable PostgreSQL + pgvector >= 0.7 cluster (`TYR_REQUIRE_DB_TESTS=1`).
- **Pending phase scope:** Full H03 execution features (missing checkpoint version recovery, replay/concurrency/restart integration), H04 business routes/auth/CSRF/rate limits/OpenAPI type generation, H07 shell/cart/browser walkthrough (and shell unit tests), H08 Compose/CI/SRI packaging, H09 independent acceptance, and separately authorized H10 hosted deployment remain unimplemented.
