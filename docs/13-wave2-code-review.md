# Wave 2 implementation review

Reviewed commit: `ece4e67c11f309fb61e6792ce154ad87f6f93598` on
`feature/implement-shop-assistant`, 2026-12-08.

Scope: review the integrated H00/H01/H02/H05/H06 work and the remaining scaffold against
[`contracts/v1.md`](contracts/v1.md) and the execution plan. This review changes documentation
only. No application fixes or agent dispatches are authorized by this report.

## Assessment

The foundation compiles and both remotes have passing component tests. H02 provides useful
data/retrieval interfaces and offline tests, but its live database acceptance remains partial.
The shell is a placeholder and the API exposes health/readiness/OpenAPI only. The shopper
walkthrough is not implemented end to end.

Proceed next with backend readiness: close the H02 verification gap and implement H03/H04.
Carry the findings below into those assignments. Integration of code into the branch does
not establish that a task's exit criteria passed.

Most harness/API defects below are in the preserved scaffold, which H03/H04 have not completed.
They are not attributed to the catalog, assistant, or H02 changes as new regressions.

## Findings

### R01 — P1: The packaged product-finder manifest cannot be parsed

Source: [`harness/skills/product-finder.yaml:6`](../harness/skills/product-finder.yaml#L6)
and [`harness/app/skills.py:15`](../harness/app/skills.py#L15).

The question values are unquoted scalars inside YAML flow mappings and contain `?`.
Constructing `Registry(Path('skills'))` from the harness directory raises `yaml.parser.ParserError`
at line 6. With database access available, application lifespan still fails when loading the
registry. Python import, lint, and data-unit tests do not exercise this startup path.

Owner: H03. Quote or restructure the manifest values and test loading the actual packaged
manifests. Verify application lifespan against a seeded database, not only the registry class.

### R02 — P1: A negated memory request is treated as consent

Source: [`harness/app/providers.py:15`](../harness/app/providers.py#L15),
[`providers.py:74`](../harness/app/providers.py#L74), and
[`harness/app/turn.py:185`](../harness/app/turn.py#L185).

`EXPLICIT_SAVE` matches the word `remember` without considering negation. The deterministic
input `Do not remember that I shop for a cat` sets save intent and reaches the preference-write
path. The turn reports that it saved the preference. The hosted extraction guard also uses
this permissive regex; it cannot independently establish affirmative consent.

Owner: H03. Distinguish affirmative save, negation, forget/clear, and quoted examples before
writing memory. Add negative-consent cases that assert no preference write or saved confirmation.

### R03 — P1: Provider limits are per call, not per turn

Source: [`harness/app/providers.py:87`](../harness/app/providers.py#L87),
[`providers.py:103`](../harness/app/providers.py#L103), and
[`harness/app/turn.py:74`](../harness/app/turn.py#L74).

Each invocation of `structured` has its own repair loop. A local HTTP mock returning invalid
then valid JSON for extraction, and invalid then valid JSON for generation, produces four
chat calls. The frozen contract allows two primary calls and one repair total. The turn
service has no shared 20-second deadline; a per-request HTTP timeout does not bound the full
sequence of extraction, embedding, generation, and repair.

Owner: H03. Use a per-turn call allowance and deadline, propagate remaining time, and prove
cancellation/failure leaves no committed turn or preference change. Keep API timeout handling
aligned through H04.

### R04 — P1: The preference-list SQL fails at execution

Source: [`api/Tyr.Api/ReadModel.cs:24`](../api/Tyr.Api/ReadModel.cs#L24).

The label expression is `key||': '||value#>>'{}'`. PostgreSQL evaluates the text concatenation
before the JSON extraction, then rejects the resulting text operand to `#>>`. Executing the
same expression in PGlite's PostgreSQL engine returns `42883: operator does not exist: text
#>> unknown`. The adjacent snapshot query already parenthesizes the JSON extraction.

Owner: H04. Correct the expression and test the complete preference query on PostgreSQL using
both empty results and actual saved values. The current build passes because compilation does
not validate SQL. This method is not yet exposed through a public preference route.

### R05 — P2: Saved defaults and their provenance survive incorrectly

Source: [`harness/app/turn.py:98`](../harness/app/turn.py#L98) and
[`turn.py:109`](../harness/app/turn.py#L109).

Two isolated turn-path checks reproduced contract violations:

- A saved `preferredBudgetCents=2000` fills `budgetMaxCents` but leaves `budgetInclusive=false`.
  The frozen contract requires saved budgets to be inclusive, so an exactly-$20 item is wrongly excluded.
- A checkpoint with `speciesFromPreference=true` and species `cat` still uses that default and
  reports `preferredSpecies` as applied after the saved preference list is empty. Clearing the
  preference does not invalidate its checkpoint-derived value/provenance.

Category and budget lack equivalent durable provenance, so subsequent-turn labeling also
needs explicit coverage. Historical messages should remain an accurate record; clearing a
default affects future context rather than rewriting the transcript.

Owner: H03. Track field origin, apply inclusive saved budgets, and reconcile inherited defaults
after clear/change operations while preserving explicit shopper constraints. Coordinate any
new checkpoint fields with the coordinator and H02.

### R06 — P2: Valid citation IDs do not establish claim support

Source: [`harness/app/turn.py:36`](../harness/app/turn.py#L36).

`validate_generation` accepts the sentence `This product is guaranteed to cure kidney disease.`
when it cites an existing toy record. The current guard checks IDs, selected policy keywords,
and prices; it does not reject this unsupported assertion. The reproduction uses a fabricated
model response and is a guard test, not medical advice or a live-model result.

Owner: H03. Constrain factual output to authoritative product/policy fields, choose safe
fallbacks for unsupported generated claims, and add adversarial output cases. Do not describe
citation-subset checks alone as proof of semantic grounding. Retain all actual retrieved IDs
in retrieval audit events even when generated citations are dropped.

### R07 — P2: Circuit-breaker state is stored in a transient typed client

Source: [`api/Tyr.Api/Program.cs:13`](../api/Tyr.Api/Program.cs#L13) and
[`api/Tyr.Api/HarnessClient.cs:10`](../api/Tyr.Api/HarnessClient.cs#L10).

The instance fields `failures` and `blockedUntil` belong to `HarnessClient`, registered through
`AddHttpClient<HarnessClient>`. Typed clients are registered transiently, so ordinary separate
request resolutions do not share this state. The intended five-failure circuit will not
accumulate across those instances. This is a source/lifetime finding; a cross-request breaker
test was not run because the business routes are not implemented.
[Microsoft's typed-client documentation](https://learn.microsoft.com/en-us/dotnet/core/extensions/httpclient-factory)
confirms the registration lifetime.

Owner: H04. Put breaker state at the required service/handler lifetime and test failures across
separate incoming requests. Do not add automatic retries of turn writes.

### R08 — P2: The default web test command fails before testing the remotes

Source: [`scripts/test-web.mjs:9`](../scripts/test-web.mjs#L9).

Without arguments, the runner starts `shell`, which has no specs. Angular exits with `No tests
found` and the runner stops before assistant/catalog. Directly selecting the two implemented
remotes passes 18 tests. Thus the two component suites pass, but the repository's default
web test entry point is not green.

Owner: coordinator/foundation follow-up. Make the default command run the currently applicable
suites and report missing shell coverage explicitly. H07 must add meaningful shell tests;
do not hide missing required tests with an unconditional pass option.

### R09 — P1 for the validation environment: Role tests need an isolated cluster

Source: [`harness/tests/conftest.py:123`](../harness/tests/conftest.py#L123) and
[`harness/tests/test_postgres_integration.py:145`](../harness/tests/test_postgres_integration.py#L145).

The fixture accepts `DB_URL` as a fallback for `TYR_TEST_DB_URL`. The privilege test generates
random credentials and provisions the cluster-global `tyr_app` and `tyr_api` roles. Creating
a temporary database does not isolate those role-password changes. Running this suite against
a shared application cluster can replace runtime credentials. These tests were not run here.

Owner: H02 verification follow-up. Require an explicitly identified disposable test cluster,
remove implicit application-DB selection, and make configured-but-unreachable test servers
fail acceptance rather than silently skipping. Never run these tests against the hosted demo
database. Preserve explicit skips for optional local runs without a configured test environment.

### R10 — P2: Local catalog filtering cannot implement full-catalog search

Source: [`web/projects/catalog/src/app/app.ts:122`](../web/projects/catalog/src/app/app.ts#L122),
[`app.spec.ts:242`](../web/projects/catalog/src/app/app.spec.ts#L242), and
[`docs/03-frontend.md`](03-frontend.md).

The remote filters only its supplied `products` array. The API contract defaults to 20 records
while the seed has 24. A local filter cannot discover omitted records and can show a false
empty result. The report acknowledges these are display filters, but the design requires
server-side filtering. Using them as the final shop filter would violate that ownership.

Owner: H05 follow-up with H07. Use one authoritative filter path. The planned correction is
shell-owned controls issuing API queries; remove the duplicate remote-local filtering controls
and update their tests. Retain the card/detail and cart-intent behavior.

## Additional H03/H04/H07 obligations

These are unfinished planned features rather than newly established regressions:

- H03 must handle missing checkpoint versions safely instead of propagating `ValueError`,
  execute the pinned supported definition, and prove replay/race/restart/closure atomicity.
- H04 must implement business routes, cookie/CSRF/ownership middleware, payload validation,
  rate limits, and generated OpenAPI types. `.env.example` currently names `tyr_app` for the API;
  change it to the restricted `tyr_api` role before using that configuration.
- H07 must implement shell API access, cart, routing, reload, and error recovery. Assistant
  draft clearing currently depends on message-count growth; add a case where another tab's
  transcript update arrives while a local draft is unsent. Clear only the acknowledged local
  submission, not arbitrary text when a remote transcript grows.
- H08 still owns versioned manifest/SRI loading, chunk-complete asset packaging, API-versus-SPA
  routing, Compose, and CI. The current assembly is a foundation script, not that final design.

## Validation performed on the reviewed revision

| Check | Working directory | Result |
| --- | --- | --- |
| `uv run --locked ruff check app tests --output-format concise` | `harness/` | Pass |
| `uv run --locked ruff format --check app tests` | `harness/` | Pass, 20 files formatted |
| `uv run --locked pytest -q` | `harness/` | 22 passed, 5 skipped |
| `dotnet build api/Tyr.Api/Tyr.Api.csproj --no-restore -v minimal` | repository root | Pass, no warnings/errors |
| `node scripts/test-web.mjs assistant catalog` | repository root | Pass, assistant 8 and catalog 10 tests |
| `node scripts/test-web.mjs` | repository root | Fail, shell has no matching specs |
| `node scripts/build-web.mjs` | repository root | Pass, three production builds and site assembly |
| `node scripts/build-web.mjs --typecheck` | repository root | Pass, three development compilations |
| Load packaged registry | `harness/` | Fail, YAML parser error R01 |
| Preference label SQL in an in-memory PGlite engine | repository root | Fail, PostgreSQL error `42883` R04 |
| Shared-repair allowance with local `httpx.MockTransport` | `harness/` | Four chat calls, exceeds contract R03 |
| Isolated turn-state checks | `harness/` | Reproduced R02 and R05 |
| Fabricated generated-answer guard check | `harness/` | Reproduced unsupported-claim acceptance R06 |

The state checks used the existing fake connection/pool fixtures and mocked repository reads,
so they prove control-flow/output defects, not live database durability. Because R01 prevents
normal registry loading, those checks constructed an in-memory registry from the same manifests
with only question scalars quoted in the test input. No repository manifest was changed.

PGlite was used only for the isolated SQL expression. It does not establish that the H02
PostgreSQL/pgvector integration tests pass. No Docker or native PostgreSQL executable was
available, and the five live tests skipped without a configured database. No hosted provider,
browser end-to-end, Compose, deployment, or cold-start acceptance was run.

## Minimal reproductions

From `harness/`, registry loading should succeed but currently raises the reported parser error:

```python
from pathlib import Path
from app.skills import Registry
Registry(Path('skills'))
```

Execute this SQL in PostgreSQL/PGlite to reproduce the preference expression failure:

```sql
SELECT key || ': ' || value #>> '{}' AS label
FROM (VALUES ('preferredSpecies', '"cat"'::jsonb)) AS prefs(key, value);
```

From `harness/`, the consent and claim guards can be checked without a live model or database:

```python
from app.models import Generation
from app.providers import extract_deterministic
from app.turn import validate_generation

assert extract_deterministic('Do not remember that I shop for a cat').save_preference is True
evidence = [{
    'id': 'prod_pounce_mouse', 'kind': 'product', 'title': 'Mouse',
    'excerpt': '$12.50 toy', 'url': None,
}]
result = validate_generation(Generation(
    answer='This product is guaranteed to cure kidney disease.',
    citations=['prod_pounce_mouse'],
), evidence)
assert result[2] is None  # Current behavior accepts the unsupported answer.
```

The assertions above document existing defects. Future regression tests must assert the
corrected observable behavior instead.

## Next phase

Use [Wave 3 execution plan](14-wave3-execution-plan.md) for assignments, ownership, acceptance
checks, and ordering. This review does not mark H02's live checks complete or authorize H10.
