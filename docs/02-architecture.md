# 02 — Architecture

## 1. Containers and trust zones

```mermaid
flowchart TB
  subgraph public["Public zone"]
    B["Browser<br/>shell + assistant remote + catalog remote"]
  end
  subgraph edge["Edge (Cloudflare Worker: tyr-edge)"]
    W["Routing, static assets,<br/>request ID minting"]
  end
  subgraph app["Application zone (private)"]
    A["ASP.NET Core API<br/>tyr-api"]
    H["Python harness<br/>tyr-harness"]
  end
  subgraph data["Data zone"]
    D[("Postgres 17 + pgvector")]
  end
  subgraph ext["External"]
    M["Chat provider"]
    E["Embedding provider"]
  end

  B -->|HTTPS| W
  W -->|"/api/* → container binding"| A
  A -->|"HTTP + X-Harness-Token<br/>harness.internal"| H
  A -.->|"read-only SQL"| D
  H -->|"read/write SQL"| D
  H --> M
  H --> E
```

Trust boundaries and what crosses them:

| Boundary | Crossing allowed | Enforced by |
| --- | --- | --- |
| Browser → Worker | HTTPS, first-party cookies | TLS; same-origin; no CORS needed |
| Worker → API | Whole request, plus `X-Request-Id` | Container binding; API never reachable except through the Worker's route |
| API → Harness | Internal JSON + `X-Harness-Token`, `X-Request-Id` | Shared secret header, private hostname; harness has no public route |
| API → DB | Role `tyr_api`: `SELECT` everywhere, `INSERT/UPDATE` on `visitors` only | Two roles; the API's only write is identity rows |
| Harness → DB | Role `tyr_app`: read/write on all `tyr` tables | Connection-string secret only present in harness env |
| Harness → providers | Outbound HTTPS with API key | Key stored as container secret |

**Decision:** the harness has no public hostname. The edge Worker routes only `/api/*` and
static assets. The API reaches the harness through a container outbound intercept that
resolves `harness.internal` to the harness binding ([08 §2](08-deployment.md#2-cloudflare-wiring)).

## 2. One turn, end to end

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant W as Worker
  participant A as API (.NET)
  participant H as Harness (Python)
  participant P as Provider
  participant D as Postgres

  B->>W: POST /api/v1/sessions/{id}/turns<br/>{turnId, expectedRevision, message}
  W->>W: reuse or mint X-Request-Id
  W->>A: same request + X-Request-Id
  A->>A: verify visitor cookie, ownership, rate limit, body
  A->>H: POST /internal/v1/sessions/{id}/turns<br/>+ X-Request-Id, X-Harness-Token
  H->>D: BEGIN READ ONLY; read session/revision, replay row, checkpoint, transcript, preferences
  H->>D: COMMIT read snapshot; release connection
  H->>H: route skill, assemble context
  H->>D: eligibility query (species/category/price/in_stock)
  H->>P: embed query (cached)
  H->>D: rank eligible rows by vector distance
  H->>P: bounded extraction and answer-generation calls
  H->>H: validate structured output + citation IDs
  H->>D: BEGIN; SELECT session FOR UPDATE; recheck owner/status/replay/revision
  H->>D: insert turn, update checkpoint, retrieval events, preferences, revision+1; COMMIT
  H-->>A: result + revision
  A-->>W: response
  W-->>B: response
```

Ordering rules that the implementation must preserve:

1. **No row lock or connection is held during provider work.** A repeatable-read snapshot is
   released before retrieval/model calls. Provider failure leaves no durable turn state.
2. **Revision and ownership are rechecked under the commit lock.** The final transaction locks
   the session and checks status, visitor, replay ID, and expected revision before writing.
3. **Turn, checkpoint, evidence IDs, explicit preference updates, and revision commit together.**
   The turn row stores the shopper input and complete assistant result; reads expand it into
   user/assistant transcript messages.
4. **Only evidence actually retrieved for the turn is persisted.** Citation IDs are validated
   against that set before commit.

## 3. Session lifecycle

```mermaid
stateDiagram-v2
  [*] --> Active: POST /api/v1/sessions
  Active --> Active: turn (revision+1)
  Active --> Active: preference update (visitor scope)
  Active --> Closed: DELETE /api/v1/sessions/{id}
  Closed --> [*]
```

- Creating a session is explicit (`POST /api/v1/sessions`). A double-submit may create an unused
  second session; the shell disables the button while the request is in flight and the orphan is
  harmless, so no dedupe table is introduced for it.
- A new chat closes nothing implicitly. The visitor may hold many sessions; only one is
  active in the UI.
- `GET /api/v1/sessions/{id}` returns 404 for unknown **and** foreign sessions. No 403, no
  existence leak.
- Reload flow: shell keeps `sessionId` in `localStorage`; on load it calls
  `GET /api/v1/sessions/{id}`; on 404 it creates a new session and says so in the UI.

## 4. Request identity and tracing

| Hop | Header | Rule |
| --- | --- | --- |
| Browser → Worker | `X-Request-Id` optional | Edge/API mints UUIDv7 if absent; supplied IDs are validated |
| Worker → API | `X-Request-Id` | Forwarded unchanged; API ensures one exists |
| API → Harness | `X-Request-Id` | Same value; harness includes it in every log line |
| Harness → DB | `turns.request_id`, `retrieval_events.request_id` | Stored, so a stored answer is traceable to the request that made it |
| Response | `X-Request-Id` echoed | Reviewer can copy one ID from the browser network tab |

Turn call ceilings and compatible edge/API/harness deadlines are defined in
[the v1 contracts](contracts/v1.md).

Log line schema (both services, JSON):

```json
{
  "ts": "2026-12-07T13:24:29.412Z",
  "level": "info",
  "service": "harness",
  "requestId": "018f...",
  "visitorId": "8b1f...",
  "sessionId": "d0c4...",
  "turnId": "a3c9...",
  "event": "turn.committed",
  "revision": 7,
  "latencyMs": 1834,
  "skill": "product-finder",
  "workflowVersion": "1.0.0"
}
```

`event` is a closed vocabulary (`turn.received`, `retrieval.done`, `model.done`,
`turn.committed`, `turn.conflict`, `skill.selected`, `memory.upserted`). Free-text log
messages are not used for anything a test asserts on.

## 5. Failure behaviour

| Failure | Observed behaviour | Recovery |
| --- | --- | --- |
| Provider timeout/5xx | 503 `provider_unavailable`, no turn written, revision unchanged | Shopper retries; shell shows "try again" and keeps the draft |
| Harness down | API returns 503 with `Retry-After: 5`; catalog and preferences still read | Worker/API remain healthy; readiness reports `harness: down` |
| Harness restarts mid-turn | Turn never commits; retry with same `turnId` starts clean | No partial transcript is possible (single transaction) |
| Two tabs send the same revision | Second gets 409 with `currentRevision`; shell reloads and re-renders | No lost turn, no duplicated turn |
| Duplicate `turnId` after success | Stored result returned, `replayed: true` | Idempotent retry |
| Postgres unreachable | API readiness fails; Worker serves a maintenance page for `/api` | Container restart; data survives in Supabase |
| Container asleep (hosted) | First request after idle pays cold start; request still succeeds within Worker timeout budget | Pre-warm before interview ([08 §6](08-deployment.md#6-operations-runbook)) |

## 6. Decisions and rejected alternatives

| Decision | Chosen | Rejected alternative | Why |
| --- | --- | --- | --- |
| Remote composition | Angular Elements custom elements resolved from a same-origin manifest | Native Federation (`loadRemoteModule`) and Module Federation | Elements keeps the shell free of build-time knowledge of remote internals and avoids a community plugin on the deploy-critical path. Native Federation's manifest+`loadRemoteModule` model is the documented alternative; the manifest contract here survives a later switch, and the adapter version must track Angular's major. |
| Container egress | `enableInternet: true` for Supabase TCP and provider HTTPS; intercept only for `harness.internal` | Assuming "private" means no internet | Cloudflare's outbound intercepts are HTTP/HTTPS-only and `enableInternet` defaults to false, so the database connection needs explicit egress while the harness path stays intercepted ([08 §2](08-deployment.md#2-cloudflare-wiring)). |
| Turn transport | Single JSON response | SSE token streaming | The demo must prove checkpoint/resume and citations, not streaming. Streaming would add a second lifecycle (replay, disconnect, resume) to test for no acceptance value. Documented as an extension point, not a gap. |
| Agent composition | Small explicit DAG (step/branch) executed by the harness | Framework agent loop | The brief requires controlled transitions, validated outputs, and a pinned workflow version per checkpoint. A general loop makes "which step wrote what" unprovable in a 3-minute review. |
| Session reads | API reads session/preference rows directly with a read-only role | API proxies every read to the harness | Reads dominate; a local indexed read is faster and keeps the harness stateless for GETs. Write ownership stays single. |
| Conversation storage | Postgres rows, no process state | In-process session store | Reload and restart must both work. Only Postgres satisfies both at once. |
| Visitor identity | Signed HTTP-only cookie | Local storage token + `Authorization` header | Cookie cannot be read by page scripts, is sent automatically on reload, and needs no client-side token handling. CSRF handled by `SameSite=Lax` + origin check. |
| Embedding storage | One `vector(1536)` column per corpus with an `embedding_models` registry row | Generic `vector` column with per-model expression indexes | At demo scale a fixed dimension is simpler and makes "query model == index model" a startup assertion instead of a subtle recall bug. |
| Migrations | Plain SQL files + a 40-line runner | Full ORM migration tool | Same SQL must run on Supabase and Compose, and the demo has ~12 tables. A runner with ordered files and a `schema_migrations` table is enough and has no ORM drift. |

## 7. Repository layout (target)

```
Tyr/
├── agent.md                 # requirements (authority)
├── docs/                    # this plan
├── web/                     # Angular 22 workspace
│   ├── projects/shell/      # routing, visitor/session, remote loader
│   ├── projects/assistant/  # chat, citations, follow-ups
│   └── projects/catalog/    # product grid + details
├── api/                     # ASP.NET Core 10 (Tyr.Api, Tyr.Api.Tests)
├── harness/                 # Python 3.13 (app/, skills/, workflows/)
├── db/                      # migrations/, seed/, embeddings/
├── deploy/                  # wrangler.jsonc, compose.yaml, Dockerfiles, nginx
└── scripts/                 # smoke.sh, seed.sh, prewarm.sh
```

Module boundaries: `api` and `harness` share no code, only the JSON contract in
[04 §4](04-backend-api.md#4-internal-harness-contract) and the SQL schema in
[06](06-data-cache.md). `web` consumes only `/api` and the remote manifest.
