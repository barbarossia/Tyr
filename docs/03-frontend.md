# 03 — Frontend

Angular 22 workspace, three projects, one page. The shell owns navigation, identity, and every
network call. The two remotes are presentational components packaged as custom elements.

## 1. Composition and ownership

```mermaid
flowchart LR
  subgraph shell["shell (project: shell)"]
    R["Router: /chat, /catalog/:id"]
    S["SessionStore (signals)"]
    C["ApiClient"]
    L["RemoteLoader"]
  end
  subgraph remotes["remotes (independent builds)"]
    AS["<tyr-assistant>"]
    CA["<tyr-product-grid>"]
  end
  L -->|"script + manifest"| AS
  L -->|"script + manifest"| CA
  S -->|"props"| AS
  S -->|"props"| CA
  AS -->|"CustomEvent"| C
  CA -->|"CustomEvent"| C
  C -->|"fetch /api/*"| API[(API)]
```

| Concern | Owner | Rule |
| --- | --- | --- |
| Routing, layout, theme | shell | Remotes never touch `window.location` or the router |
| Visitor/session state | shell `SessionStore` | Remotes receive immutable snapshots as props |
| Network access | shell `ApiClient` | Remotes have no `HttpClient` and no API base URL |
| Chat rendering, citation UI, follow-ups | assistant remote | Emits intents; renders whatever snapshot it is given |
| Product cards and details | catalog remote | Emits open/add intent; never mutates the cart or the chat |

**Decision:** unidirectional flow with the shell as the only network client. A remote that
called the API directly would need the visitor cookie semantics, revision handling, and 409
recovery duplicated in two bundles; the demo's point is one consistent contract.

## 2. Remote packaging and loading

Each remote is built as a standalone Angular app with a single entry bundle, then registered
as a custom element in its own bootstrap:

```ts
// projects/assistant/src/bootstrap.ts
const el = createCustomElement(AssistantComponent, { injector });
customElements.define('tyr-assistant', el);
```

The shell resolves remotes at runtime from a manifest it fetches on startup:

```jsonc
// GET /remotes/manifest.json
{
  "schemaVersion": 1,
  "generatedAt": "2026-12-07T12:00:00Z",
  "remotes": {
    "assistant": {
      "version": "1.4.0",
      "entry": "/remotes/assistant/1.4.0/remote.js",
      "styles": ["/remotes/assistant/1.4.0/remote.css"],
      "element": "tyr-assistant",
      "integrity": "sha384-..."
    },
    "catalog": {
      "version": "1.2.3",
      "entry": "/remotes/catalog/1.2.3/remote.js",
      "styles": ["/remotes/catalog/1.2.3/remote.css"],
      "element": "tyr-product-grid",
      "integrity": "sha384-..."
    }
  }
}
```

Loader behaviour:

1. Fetch manifest with `cache: 'no-cache'` (short TTL at the edge, see [06 §7](06-data-cache.md#6-caching)).
2. For each remote, inject `<link rel="stylesheet">` and `<script type="module" src=... integrity=...>`.
3. Await `customElements.whenDefined(element)` with a 5 s timeout.
4. On failure, render a degraded state: the shell still shows the transcript and a
   "chat unavailable, retry" banner. The page must never white-screen because one remote failed.

**Decision:** versioned, immutable asset paths (`/remotes/<name>/<semver>/...`) with the
manifest as the only mutable pointer. A rollback is a one-line manifest change; no shell
redeploy. Hashed filenames alone would not give a named version to roll back to.

## 3. Props and events (the component contract)

Typed in `web/projects/shared/contracts.ts`, imported by all three builds. This file is the
frontend's only coupling between shell and remotes.

```ts
export interface Citation {
  id: string;                      // productId or passageId
  kind: 'product' | 'policy';
  title: string;
  excerpt: string;
  url: string | null;
}

export interface CatalogItem {
  productId: string;
  name: string;
  species: Array<'cat' | 'dog' | 'bird' | 'fish' | 'small-pet'>;
  category: 'toy' | 'food' | 'bed' | 'litter' | 'grooming' | 'travel';
  kind: 'product' | 'service';
  priceCents: number;
  currency: 'USD';
  inStock: boolean;
  imageAlt: string;
  summary: string;
}

export interface SessionSnapshot {
  sessionId: string;
  revision: number;
  messages: Array<{
    turnId: string;
    role: 'user' | 'assistant';
    text: string;
    citations: Citation[];
    products: CatalogItem[];
    followUp: { text: string; kind: 'clarify' | 'suggest' } | null;
    preferencesApplied: Array<'preferredSpecies' | 'preferredCategory' | 'preferredBudgetCents'>;
  }>;
  workflow: {
    skill: string | null;
    version: string | null;
    state: 'idle' | 'collecting' | 'answering';
    fields: Record<string, string | number | boolean | null>;
    pendingQuestion: string | null;
  };
  preferences: Array<{ key: string; value: string | number; label: string }>;
  busy: boolean;
  notice: { kind: 'info' | 'warn' | 'error'; text: string } | null;
}

export interface AssistantProps {
  snapshot: SessionSnapshot;
  skills: Array<{ id: string; name: string; description: string }>;
}

export interface CatalogProps {
  products: CatalogItem[];
  selectedProductId: string | null;
  loading: boolean;
}
```

The API snapshot is the durable part of this view model. The shell adds transient `busy` and
`notice` values; they are not persisted by the API. Catalog item and turn fields follow
[`contracts/v1.md`](contracts/v1.md).

Event names and payloads (all `bubbles: true, composed: true`, `detail` type-checked by the
shell's listener):

| Event | Emitted by | Detail | Shell reaction |
| --- | --- | --- | --- |
| `tyr:turn-intent` | assistant | `{ message: string }` | Mint `turnId`, POST turn, update snapshot |
| `tyr:product-open` | assistant, catalog | `{ productId: string }` | Navigate to `/catalog/:id`, load detail |
| `tyr:product-add-to-chat` | catalog | `{ productId: string }` | Pin the product into the chat composer as a chip |
| `tyr:cart-add` | catalog | `{ productId: string, quantity: number }` | Validate and add/update cart entry in shell |
| `tyr:cart-remove` | catalog | `{ productId: string }` | Remove cart entry in shell |
| `tyr:cart-quantity-change` | catalog | `{ productId: string, quantity: number }` | Validate and update quantity in shell |
| `tyr:session-reset` | assistant | `{}` | Create a new session, keep preferences |
| `tyr:preference-clear` | assistant | `{ key: string }` | `DELETE /api/v1/preferences/{key}` |
| `tyr:retry` | assistant | `{}` | Retry the last failed turn with the same `turnId` |

Props are assigned as element properties, not attributes (no string marshalling of objects):

```ts
const el = document.querySelector('tyr-assistant') as TyrAssistantElement;
el.snapshot = snapshot();          // signal → property
```

## 4. Turn UX, including the reload and conflict paths

Happy path: the assistant disables the composer while `snapshot.busy`, renders the user message
optimistically from the intent, then renders the assistant message when the snapshot arrives.

Reload (walkthrough step 4): the shell reads `sessionId` from `localStorage`, calls
`GET /api/v1/sessions/{id}`, and renders the stored transcript and pending question. The composer
placeholder reflects the pending question ("What kind of product?"), so the reviewer sees the
workflow survived before typing.

Revision conflict (two tabs): the POST returns `409` with `currentRevision`. The shell
discards its optimistic message, refetches the session, and shows a notice: *"This chat was
updated in another tab. Your message wasn't sent — send it again."* The typed text is kept in
local state, not cleared. This is the only UX rule that must not be skipped: a silent drop
would look like a lost turn in a review.

Duplicate turn: if the same `turnId` was already stored, the response is the stored result and
the shell renders it without a duplicate optimistic bubble (`replayed: true`).

Rate limit: `429` → composer disabled with a countdown from `Retry-After`; no message loss.

## 5. Assistant rendering rules

- **Citations are chips, not inline footnotes.** Each chip shows the source title; expanding it
  shows the excerpt exactly as stored in the evidence row. Chips are grouped by kind
  (products first, then policy) and ordered by their appearance in the answer.
- **Prices come from `ProductCard.priceCents`, never from the answer string.** If the model
  writes "$18.00" and the row says `1750`, the card shows `$17.50` and the mismatch is logged
  as `answer.price_mismatch` for the deterministic test suite.
- **A preference-derived constraint is labelled.** When the answer uses a saved preference the
  message carries a badge: *"Using your saved preference: shops for cats."* This is the visible
  proof for walkthrough step 5.
- **Policy fallback is a first-class state.** If the harness returns `fallback: "no_evidence"`,
  the assistant renders: *"The demo knowledge base doesn't cover that."* plus a suggestion of
  covered topics. It must not render an uncited policy sentence.
- **No-evidence catalog result asks one question.** "Nothing matches under $15. Raise the budget
  or change the product type?" with two buttons that prefill the composer.

## 6. Product grid

The catalog remote renders product and clearly labeled fictional service cards from the
`CatalogItem` records it receives. Detail view is a route in the shell (`/catalog/:id`) that
renders the remote in detail mode. Filtering happens server-side. The shell owns the cart and
persists only item IDs and quantities; after reload it fetches current authoritative records.
Unavailable/deleted items are shown as unavailable and excluded from subtotals. Quantity is
bounded to 1–99, totals are checked integer-cent USD arithmetic, and adding a service does not
book an appointment. The remote never mutates cart state itself.

## 7. Build, state, and quality defaults

- **Standalone components, signals, zoneless change detection** (`provideZonelessChangeDetection()`).
  No `NgModules` in new code; no `zone.js` in the bundle. Angular Elements on zoneless is not
  verified by this plan's research, so M2 includes a spike: if `createCustomElement` misbehaves
  without zone.js, the remotes keep `zone.js` while the shell goes zoneless. The decision is
  recorded at M2, not assumed now.
- **No cross-remote store.** Shell holds the only store; remotes are pure functions of props.
- **Accessibility:** transcript is a `role="log"` with `aria-live="polite"`; new assistant
  messages move focus to the message header, not the composer; all chips are real buttons with
  `aria-expanded`; color contrast ≥ 4.5:1; no motion beyond 150 ms.
- **Bundle budgets:** shell ≤ 180 KB gzip, assistant remote ≤ 120 KB, catalog remote ≤ 90 KB.
  CI fails on budget breach.
- **CSP:** `script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'`. Remotes are
  same-origin, so no `unsafe-eval` and no third-party script origin.
- **Tests:** component tests with `TestBed` for rendering rules (citation chips, fallback
  states, price source); one Playwright spec for the full walkthrough ([09 §3](09-observability-testing.md#3-test-matrix)).
