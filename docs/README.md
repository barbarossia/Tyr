# Tyr — Design and Implementation Plan

Tyr is a pet-store shopping assistant demo. A reviewer opens one URL, has a short
conversation, reloads the page, asks a follow-up, and then starts a new chat where a saved
preference is recalled. This document set is the implementation plan for the system described
in [`../agent.md`](../agent.md); `agent.md` remains the authority on requirements.

## Reading order

Read [Revised implementation plan](11-revised-implementation-plan.md) first for the current
status, documentation corrections, and remaining milestones. It takes precedence over
conflicting execution details below; `agent.md` remains the requirements authority.
Use [Agent execution and handoff plan](12-agent-execution-plan.md) to assign the work to
other agents with explicit ownership, prerequisites, validation, and result reports.

| # | Document | Answers |
| --- | --- | --- |
| 01 | [Overview](01-overview.md) | What are we building, what is out of scope, how does each interview step map to a mechanism? |
| 02 | [Architecture](02-architecture.md) | How do the services fit together, and what happens on one turn? |
| 03 | [Frontend](03-frontend.md) | How do the shell and remotes compose, and how does state move between them? |
| 04 | [Backend API](04-backend-api.md) | What is the public contract, visitor identity, and turn consistency rule? |
| 05 | [Harness, LLM and RAG](05-harness-llm-rag.md) | How are skills, workflows, checkpoints, retrieval, and memory executed? |
| 06 | [Data and Cache](06-data-cache.md) | What is the schema, vector index policy, seed strategy, and caching plan? |
| 07 | [Build and Pipeline](07-build-pipeline.md) | How is each artifact built, versioned, tested, and promoted? |
| 08 | [Deployment](08-deployment.md) | How is this wired on Cloudflare and Supabase, and how does it run locally? |
| 09 | [Observability and Testing](09-observability-testing.md) | How do we trace a turn and prove each acceptance criterion? |
| 10 | [Roadmap](10-roadmap.md) | In what order do we build it, and what are the exit criteria and risks? |
| 11 | [Revised implementation plan](11-revised-implementation-plan.md) | What exists now, what needs correction, and what remains to implement and verify? |
| 12 | [Agent execution and handoff plan](12-agent-execution-plan.md) | Which agent owns each task, what can run in parallel, and what evidence must each handoff include? |

Start at 01. Documents 03–06 are the ones an engineer implements from; 07–09 are the ones
that make the demo reproducible; 10 is the schedule.

## Pinned baseline

Validated 2026-12-07 against upstream release data. Pin exact patch versions in lockfiles at
M0; bumps are a deliberate, reviewed change.

| Component | Baseline | Note |
| --- | --- | --- |
| Angular | 22.3.x | Supported until 2028-06-30. Standalone APIs, signals, zoneless. |
| .NET / ASP.NET Core | 10.0.x (LTS) | Supported until 2028-11-14. OpenAPI 3.1 by default. |
| Python | 3.13 | Project decision; verify at M0 against the FastAPI/uv matrix. |
| FastAPI / Pydantic | 0.165.x / 2.14.x | Structured output validation. |
| PostgreSQL + pgvector | 17 + 0.8.7 locally | Supabase's server major and extension version are provider-controlled; M1 reads them back and fails readiness if too old. |
| Node.js | 24.x LTS | Build-time only for Angular. |
| Cloudflare | Workers + Static Assets + Containers | Containers require the Workers Paid plan; Wrangler ≥ 4.20 for `run_worker_first`. |

## Conventions in these documents

- **Decision** means a choice this plan makes and that implementation should not re-litigate
  without a recorded reason.
- **Must** statements are acceptance-bearing; **should** statements are quality defaults.
- Contracts are written as they will be implemented: JSON shapes, SQL DDL, YAML manifests.
  Field names are normative. Changing one is a plan change, not an implementation detail.
- Placeholders (`$DB_URL`, `<account-id>`) mean "supplied at deploy time". No credential,
  token, account identifier, or connection string is ever committed.

## Status

H00 (`docs/contracts/v1.md`), H01 (`docs/handoffs/H01-result.md`), and Wave 2 (`H02`, `H05`,
`H06`) are integrated on `feature/implement-shop-assistant`. Frontend builds/typecheck, `.NET`
build, catalog/assistant Vitest suites (18 tests), `ruff`, and 22 Python unit/protocol tests
pass; live PostgreSQL + pgvector checks (5 skipped tests in H02 and harness server startup in
H01) remain blocked until PostgreSQL + pgvector is available. Wave 3 (`H03`, `H04`) awaits user
authorization; hosted deployment (`H10`) is not authorized. See [the revised
plan](11-revised-implementation-plan.md) and [execution handoff](12-agent-execution-plan.md)
for the current scope.
