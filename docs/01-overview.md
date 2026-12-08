# 01 — Overview

## What Tyr is

A portfolio demo: one hosted URL, a short pet-store shopping conversation, and a reviewer who
can see the agent retrieve evidence, survive a reload mid-task, and recall a saved preference
in a new chat. Catalog and policies are fictional and seeded.

The demo exists to show four capabilities under one roof:

1. **Grounded answers** — every product or policy claim is backed by a passage retrieved for
   the current turn, and the UI shows the source title and excerpt.
2. **Interrupt-safe workflow** — a shopping task keeps its collected fields and pending
   question across a page reload and across a container restart.
3. **Explicit, visit-scoped memory** — a preference is saved only on request, recalled in a
   later session for the same visitor, and invisible to every other visitor.
4. **One contract, two environments** — the same migrations, seed data, and smoke test run
   against Docker Compose locally and Cloudflare + Supabase when hosted.

## Reviewer walkthrough → mechanism

Each interview step exercises a distinct mechanism. This table is the traceability spine for
the rest of the plan; §"Acceptance traceability" maps it to documents and tests.

| Step | Shopper says | What must happen | Mechanism | Doc |
| --- | --- | --- | --- | --- |
| 1 | "I need something for my cat." | Records species, asks for product kind | Skill `product-finder`: missing-field branch → checkpoint + targeted question | 05 §3 |
| 2 | "A toy. How long do I have to return it?" | Records category, answers with the returns policy, keeps shopping context | Mid-workflow skill switch: `store-policy` answers, then resumes `product-finder` at its pending question | 05 §4 |
| 3 | "Under $20." | Recommends eligible toys, shows price + source, excludes ≥ $20 | Constraint filter in SQL, then vector ranking over the eligible set; price is rendered from the row, not the model text | 05 §5, 06 §4 |
| 4 | Reload, then "What if I can spend up to $30?" | Same session reopens with cat + toy intact; cap becomes inclusive ≤ $30 | Session state in Postgres; transcript + checkpoint re-read on load; constraint update is a normal turn | 04 §3, 06 §3 |
| 5 | "Remember that I shop for a cat." → new chat → "Show me toys under $20." | Saves preference, recalls it in a new session, labels it as a saved preference; a fresh visitor gets asked | `MemoryStore` upsert on explicit request; context assembly adds saved defaults; new-session defaults | 05 §6 |
| 5b | New browser profile | No carry-over | Visitor is the cookie identity; new cookie → new visitor → no preferences | 04 §2 |

Guided recommendation workflows require species, category/item kind, and a budget before
retrieval. The public catalog remains browseable without a budget. A policy question that
interrupts an active shopping workflow is answered from policy evidence, then returns the
pending shopping question without discarding its checkpoint. Product/service and cart rules
are frozen in [the v1 contracts](contracts/v1.md).

**Seed requirement.** The catalog must contain, for `species=cat, category=toy`:
at least two items at `price < $20` and at least two at `price ≥ $20` (one exactly $20, to make
the boundary visible), plus one out-of-stock item in the same slice so availability filtering
is observable. This is a seed acceptance rule, not a suggestion — step 3 depends on it.

**Comparator is data.** "Under $20" persists `budgetMaxCents=2000, budgetInclusive=false`;
"up to $30" persists `3000, true`. One SQL predicate implements both modes, so the difference
between steps 3 and 4 is a stored field rather than a prompt instruction
([05 §5.1](05-harness-llm-rag.md#51-catalog)).

## System in one picture

```
Browser ──▶ Cloudflare Worker ──┬──▶ static assets (Angular shell + 2 remotes)
                                └──▶ /api/* ──▶ ASP.NET Core API ──▶ Python harness ──▶ Postgres (pgvector)
                                                                 └──▶ model + embedding providers
```

Responsibilities are split by **write ownership**, not by layer:

| Concern | Owner | Why |
| --- | --- | --- |
| Routing, visitor session, navigation | Angular shell | One shell owns the page; remotes are widgets |
| Public API, visitor identity, validation, rate limits, catalog reads | .NET API | Edge-facing contract and abuse control in one place |
| `tyr.visitors` rows | .NET API | Identity is minted where the cookie is minted; its only database write |
| Turn execution, skills, retrieval, model calls, **all conversation/preference writes** | Python harness | Agent loop must be the only writer to keep turn consistency provable |
| Catalog and policy seed data | Migrations + seed (shared) | Both services read it; nobody invents it at runtime |

## Non-goals

- No real checkout, payments, inventory, or order history.
- No account system, login, or cross-device identity; a visitor is a signed cookie.
- No multi-tenant isolation, admin console, catalog editing UI, or moderation.
- No streaming token-by-token UI in v1. A turn is a bounded request/response. (Rationale and
  rejected alternative: [02 §6](02-architecture.md#6-decisions-and-rejected-alternatives).)
- No general-purpose agent framework adoption. The workflow model is a small, explicit DAG
  because the demo's value is showing controlled transitions, not framework features.
- No auto-extracted memory. Only explicit preference requests are persisted.

## Quality attributes

| Attribute | Target | Mechanism |
| --- | --- | --- |
| Cold-path latency | p95 turn ≤ 4 s with a hosted model; ≤ 800 ms in deterministic profile | Bounded context and retrieval; turn ceilings are in [v1 contracts](contracts/v1.md) |
| Cold start | Hosted demo answers within 15 s of the first request after sleep (1–3 s typical) | Pre-warm script; readiness endpoint reports DB and harness state |
| Correctness of citations | 100% of rendered citations exist in the current turn's retrieval set | Post-generation validation; invalid IDs stripped; policy fallback if none remain |
| Durability | Reload and container restart preserve pending workflow | Every turn commits transcript + checkpoint atomically; no in-process state is authoritative |
| Isolation | Visitor A cannot read or mutate visitor B's session or preferences | `visitor_id` check on every read; 404 (not 403) on foreign IDs |
| Reproducibility | `docker compose up --build --wait` → smoke test passes with no manual step | Health-gated startup order, same migrations and seed as hosted |

## Acceptance traceability

`agent.md` acceptance criteria, restated as testable claims.

| # | Criterion | Designed by | Proven by |
| --- | --- | --- | --- |
| A1 | Hosted URL loads both remotes and completes the walkthrough with visible citations and prices | 03 §2–5, 08 §3 | E2E walkthrough test (Playwright, hosted URL) |
| A2 | Browser → API via Cloudflare; API → harness via private route; one request ID across both | 02 §4, 08 §2 | Trace assertion in smoke test; log correlation test |
| A3 | Eligibility applies before ranking; citations limited to current-turn evidence; unsupported policy question falls back | 05 §5, 06 §4 | Retrieval unit tests + golden-case tests |
| A4 | Refresh and service restart preserve pending workflow; duplicate turn ID stores once; stale revision conflicts | 04 §3, 06 §3 | Integration tests: replay, restart, concurrent-turn |
| A5 | Preference saved in one session is recalled in another for the same visitor; clearing removes it; other visitors cannot read it | 05 §6, 04 §2 | Cross-session + cross-visitor integration tests |
| A6 | Compose and hosted share migrations and seed; clean local start and hosted cold start pass the same smoke test | 06 §2, 07 §3, 08 §4 | `scripts/smoke.sh` in CI and post-deploy |
| A7 | Category/detail browsing returns authoritative product and service records and supports item-kind filters | 04 §5, 06 §2 | T25–T26 |
| A8 | Cart add/remove/quantity, integer-cent totals, reload, and availability changes are handled without silent loss | 03 §6, [v1 contracts](contracts/v1.md) | T23–T24 |
| A9 | Services are clearly labeled fictional catalog entries; adding one never creates a booking | 03 §6, [v1 contracts](contracts/v1.md) | T25 |
| A10 | Only actually applied saved preferences are labeled; current input/checkpoint precedence and clearing are correct | 04 §1, 05 §6 | T27 |
| A11 | Turn provider calls and total execution obey a bounded deadline and repair allowance | 02 §2, 05 §7, [v1 contracts](contracts/v1.md) | T29 |

Every test named here appears in the test matrix in [09](09-observability-testing.md#3-test-matrix).

## Glossary

| Term | Meaning in Tyr |
| --- | --- |
| **Visitor** | Anonymous identity in a signed HTTP-only cookie; owner of sessions and preferences |
| **Session** | One chat. Created explicitly, holds a transcript, a revision, and at most one active workflow checkpoint |
| **Turn** | One shopper message plus the assistant result, identified by a client-supplied `turnId`, committed atomically |
| **Checkpoint** | Persisted workflow state: skill, workflow version, collected fields, pending question |
| **Skill** | Declarative manifest naming when it applies, its inputs, allowed tools, and its workflow |
| **Evidence** | A retrieved product row or policy passage, keyed by a stable ID that citations reference |
| **Memory** | Long-term, visitor-scoped preferences behind the `MemoryStore` interface |
| **Deterministic profile** | Runtime profile with fixed model outputs and deterministic embeddings, exercising the same retrieval and persistence path |
