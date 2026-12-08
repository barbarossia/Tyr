# 04 — Backend API (.NET 10)

The API is the only public surface. It owns visitor identity, validation, rate limits, the
catalog read model, and the turn contract. It performs **no** model calls and **no**
conversation writes.

## 1. Endpoint inventory

| Method | Path | Purpose | Auth | Writes |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/sessions` | Create a chat session for this visitor | cookie | via harness |
| `GET` | `/api/v1/sessions/{sessionId}` | Load transcript, workflow, preferences | cookie + ownership | no |
| `DELETE` | `/api/v1/sessions/{sessionId}` | Close a session | cookie + ownership | via harness |
| `POST` | `/api/v1/sessions/{sessionId}/turns` | Send one shopper message | cookie + ownership | via harness |
| `GET` | `/api/v1/preferences` | List this visitor's saved preferences | cookie | no |
| `PUT` | `/api/v1/preferences/{key}` | Upsert one preference | cookie | via harness |
| `DELETE` | `/api/v1/preferences/{key}` | Clear one preference | cookie | via harness |
| `GET` | `/api/v1/skills` | Discover skills (names + descriptions only) | none | no |
| `GET` | `/api/v1/catalog/products` | Filtered catalog read | none | no |
| `GET` | `/api/v1/catalog/products/{productId}` | One product | none | no |
| `GET` | `/api/healthz` | Liveness (no dependencies) | none | no |
| `GET` | `/api/readyz` | Readiness: DB + harness reachability | none | no |
| `GET` | `/api/openapi/v1.json` | OpenAPI document | none | no |

`/api/v1/skills` is public and read-only by design: the manifest's full inputs and tool list are
internal, the discovery endpoint exposes only `id`, `name`, `description`, `version`.

## 2. Visitor identity

- Cookie name `tyr_visitor`, `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=15552000`.
- Value format: `v1.<base64url(payload)>.<base64url(hmac)>` where
  `payload = visitorId|issuedAtUnixSeconds` and
  `hmac = HMAC-SHA256(VISITOR_COOKIE_KEY, "v1." + base64url(payload))`. Require at least 32
  UTF-8 bytes of key material, reject values over 256 characters, allow at most 60 seconds of
  future clock skew, and expire after 180 days.
- Minted on the first request that has no valid cookie. A malformed or tampered cookie is
  treated as absent and replaced; it is never a 401 for GET endpoints.
- Minting also upserts `tyr.visitors` (first/last seen). This is the API's **only** database
  write; all conversational state remains harness-owned ([06 §2](06-data-cache.md#2-ddl)).
- Key rotation is an explicit version change. Rotating the configured key invalidates existing
  visitor cookies; that is acceptable for the demo and must be documented before deployment.

**CSRF.** Unsafe methods (`POST`, `PUT`, `DELETE`) require both:
`SameSite=Lax` cookie, plus an `Origin` header equal to the configured public origin, plus the
custom header `X-Tyr-Client: web/1.0` (forces a preflight for any cross-origin attempt).
Missing origin or header → `403 csrf_rejected`.

**Ownership.** Every session and preference read filters by `visitor_id` from the cookie.
Unknown and foreign IDs both return `404 session_not_found`. A test asserts that a foreign
session and a random UUID produce byte-identical error bodies.

## 3. Turn contract

### Request

```http
POST /api/v1/sessions/6f1c.../turns
Content-Type: application/json
X-Tyr-Client: web/1.0
X-Request-Id: 018f2c...            # optional from browser; edge/API guarantees one
```

```json
{
  "turnId": "0f5a4d0e-6d5f-4a1e-9d7e-3f2c8a1b4c66",
  "expectedRevision": 4,
  "message": "Under $20."
}
```

Validation rules:

| Field | Rule |
| --- | --- |
| `turnId` | UUIDv4/v7, required, client-generated, stable across retries of the same message |
| `expectedRevision` | integer ≥ 0, must equal the session's current revision |
| `message` | trimmed, 1–500 characters, no control characters, valid UTF-8 |

### Success (`200`)

```json
{
  "turnId": "0f5a4d0e-6d5f-4a1e-9d7e-3f2c8a1b4c66",
  "sessionRevision": 5,
  "replayed": false,
  "assistant": {
    "text": "Here are two cat toys under $20. The Feather Pounce Mouse is $12.50 and the Crinkle Tunnel is $18.00.",
    "citations": [
      { "id": "prod_pounce_mouse", "kind": "product", "title": "Feather Pounce Mouse", "excerpt": "$12.50 · in stock · cat toys", "url": null },
      { "id": "prod_crinkle_tunnel", "kind": "product", "title": "Crinkle Tunnel", "excerpt": "$18.00 · in stock · cat toys", "url": null },
      { "id": "pol_returns_60d", "kind": "policy", "title": "Returns", "excerpt": "Unused items may be returned within 60 days of delivery.", "url": null }
    ],
    "products": [
      { "productId": "prod_pounce_mouse", "name": "Feather Pounce Mouse", "priceCents": 1250, "currency": "USD", "inStock": true, "imageAlt": "Feather toy on a string", "summary": "Cat toy" },
      { "productId": "prod_crinkle_tunnel", "name": "Crinkle Tunnel", "priceCents": 1800, "currency": "USD", "inStock": true, "imageAlt": "Collapsible fabric tunnel", "summary": "Cat toy" }
    ],
    "followUp": null
  },
  "workflow": {
    "skill": "product-finder",
    "version": "1.0.0",
    "state": "collecting",
    "fields": { "species": "cat", "category": "toy", "budgetMaxCents": 2000, "budgetInclusive": false },
    "pendingQuestion": null
  },
  "preferencesApplied": [],
  "fallback": null
}
```

`fallback` is `null` or one of `no_evidence` | `no_eligible_products`. The shape is identical
in every case; the client does not special-case a second response type.

### Errors

RFC 9457 `application/problem+json`, with a stable `code` for tests:

```json
{
  "type": "https://tyr.demo/errors/stale-revision",
  "title": "Session revision changed",
  "status": 409,
  "code": "stale_revision",
  "requestId": "018f2c...",
  "currentRevision": 7
}
```

| Status | `code` | When | Client action |
| --- | --- | --- | --- |
| 400 | `turn_payload_invalid` | Schema/validation failure, with `errors` map | Fix and resend |
| 403 | `csrf_rejected` | Origin/header check failed | None (bug) |
| 404 | `session_not_found` | Unknown, foreign, or closed session | Create new session |
| 409 | `stale_revision` | `expectedRevision` ≠ current | Refetch, re-render, resend |
| 409 | `turn_id_reused` | Same `turnId`, different `message` hash | Generate new `turnId` |
| 429 | `rate_limited` | Limiter tripped, `Retry-After` present | Countdown, retry |
| 503 | `provider_unavailable` | Model/embedding failure | Retry same `turnId` |
| 503 | `harness_unavailable` | Harness unreachable or unhealthy | Retry after `Retry-After` |

`500` is reserved for genuine defects and always includes `requestId`.

### Turn consistency rules (the API's half of the contract)

1. The API forwards `turnId`, `expectedRevision`, `visitorId`, `sessionId`, `message`, and
   `X-Request-Id`. It does not decide workflow state.
2. The API treats `200` with `replayed: true` as success; it never converts a replay into a
   conflict.
3. A `409` from the harness is passed through unchanged (same `code`, `currentRevision`), so the
   browser sees one error vocabulary.
4. The API never retries a turn automatically. Retrying is a user action with the same `turnId`.

## 4. Internal harness contract

Private, same JSON shapes as the public payloads minus transport concerns.

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/internal/v1/sessions` | Body `{visitorId}` → session snapshot |
| `GET` | `/internal/v1/sessions/{sessionId}` | Query `visitorId`; 404 on mismatch |
| `DELETE` | `/internal/v1/sessions/{sessionId}` | Query `visitorId` |
| `POST` | `/internal/v1/sessions/{sessionId}/turns` | Body `{requestId, visitorId, turnId, expectedRevision, message}` |
| `GET` | `/internal/v1/preferences` | Query `visitorId` |
| `PUT` | `/internal/v1/preferences/{key}` | Body `{visitorId, value}` |
| `DELETE` | `/internal/v1/preferences/{key}` | Query `visitorId` |
| `GET` | `/internal/v1/skills` | Full manifests for API-side projection |
| `GET` | `/internal/v1/healthz` | Liveness only; unauthenticated probe |
| `GET` | `/internal/v1/readyz` | Authenticated readiness includes DB connectivity |

Transport rules:

- `X-Harness-Token: <HARNESS_TOKEN>` required on every call; constant-time compare; missing or
  wrong → `401` and a `harness.auth_rejected` log (`requestId` only, never the token).
- `/internal/v1/healthz` is the liveness-only unauthenticated exception. Readiness and every
  other internal endpoint require the token.
- `X-Request-Id` required; the API guarantees and forwards it; the harness rejects requests
  without it (`400 missing_request_id`).
- Client timeout 23 s, one attempt, no retry. The API maps timeouts to
  `503 harness_unavailable` with `Retry-After: 5`.
- Circuit breaker: 5 consecutive failures open the circuit for 20 s, during which turns fail
  fast with `503` and readiness reports `harness: down`. Catalog and preferences reads still work.

## 5. Catalog reads

```http
GET /api/v1/catalog/products?species=cat&category=toy&maxPriceCents=2000&maxPriceMode=exclusive&inStock=true&limit=20
```

- Allowed `species`: `cat | dog | bird | fish | small-pet`. `category`: `toy | food | bed | litter | grooming | travel`.
- `maxPriceCents` + `maxPriceMode` (`exclusive` default, `inclusive`) encode the shopper's wording:
  `exclusive` → `price_cents < maxPriceCents` ("under $20"); `inclusive` → `price_cents <= maxPriceCents`
  ("up to $30"). The harness calls this same predicate; there is no second price rule in the model prompt.
- `limit` 1–50, default 20. Results ordered by `price_cents ASC, product_id ASC` for stable tests.
- Responses carry `Cache-Control: public, max-age=60` and a strong `ETag` derived from
  `seed_version` + query; `If-None-Match` → `304`.
- The catalog is read from Postgres with a read-only role, no provider involvement.

## 6. Rate limits

| Scope | Partition | Limit | Response |
| --- | --- | --- | --- |
| Session create | visitor | 10 / 5 min | 429 `rate_limited` |
| Turns | visitor | 30 / min | 429 with `Retry-After` |
| Preferences writes | visitor | 20 / min | 429 |
| Catalog reads | visitor (or IP if no cookie yet) | 120 / min | 429 |

Implemented with ASP.NET Core's built-in rate limiter (fixed window, in-process). In the hosted
deployment each container instance enforces its own window; total limit scales with instances,
which is acceptable for a demo and stated here so nobody assumes distributed limiting.

## 7. Implementation shape

```
api/
├── Tyr.Api/                  # Program.cs, Endpoints/{Sessions,Turns,Preferences,Skills,Catalog}.cs
├── Tyr.Api.Contracts/        # DTO records, JSON source-gen context, problem types
├── Tyr.Api.Infrastructure/   # VisitorCookie, HarnessClient, CatalogStore, RateLimits, RequestId
└── Tyr.Api.Tests/            # WebApplicationFactory + Testcontainers Postgres
```

- **Minimal APIs with endpoint groups** per area; `TypedResults` everywhere, no controllers.
- **Dapper** for reads (explicit SQL, no ORM mapping surprises); writes go through the harness.
- **System.Text.Json source generation** for DTOs (trim-safe, no reflection at runtime).
- **OpenAPI** via `Microsoft.AspNetCore.OpenApi`, served at `/api/openapi/v1.json`. CI runs
  `openapi-typescript` and fails if generated types differ from the committed
  `web/projects/shared/api-types.ts` — that is how frontend and backend stay in step without a
  shared build.
- **Request ID middleware** first in the pipeline: validate a supplied UUIDv4/v7 or mint UUIDv7
  if absent, push it into `ILogger` scope, forward it internally, and echo it on every response.
- **Health**: `/api/healthz` returns 200 when the process is up; `/api/readyz` returns 200 only if
  DB `SELECT 1` succeeds and the harness health call succeeds within 2 s.

## 8. Invariants to test explicitly

- No endpoint under `/api` mutates conversation state directly (`grep` gate: no `INSERT INTO
  tyr.turns` outside the harness project).
- A foreign `sessionId` and a random UUID produce identical 404 bodies and identical timing class
  (both a single indexed miss).
- `POST /turns` with a body over 2 KB is rejected before deserialization completes.
- The API never logs the message body, cookie value, or harness token.
- `DELETE /api/v1/preferences/preferredSpecies` followed by `GET /api/v1/preferences` never shows the
  key, and the next turn's context assembly contains no saved species.
