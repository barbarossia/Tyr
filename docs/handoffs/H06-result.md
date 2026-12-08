# H06 result — Build the assistant remote

Task: H06 — Build the assistant remote
Owner: assistant agent
Base SHA: `0ab5b44786073feb7426797c371b0ce929f6f2eb`
Result SHA: `01cf45da2b10a834f20495dcfa5a38483d706939` (implementation; followed by this report commit on `agent/tyr-h06-assistant`)
Branch: `agent/tyr-h06-assistant`
Status: complete
Prerequisite commits/reports checked:
- `0ab5b44786073feb7426797c371b0ce929f6f2eb` (Vitest unit-test configuration for Wave 2)
- `19bb824` (`docs/handoffs/H00-result.md`, `docs/handoffs/H01-result.md`)
- Frozen contracts in `docs/contracts/v1.md` and `web/projects/shared/contracts.ts`

## Changed paths

- `web/projects/assistant/src/app/app.ts`
- `web/projects/assistant/src/app/app.html`
- `web/projects/assistant/src/app/app.css`
- `web/projects/assistant/src/app/app.spec.ts`
- `docs/handoffs/H06-result.md`

## Behavior delivered

- **Transcript and accessibility**: Renders `user` (`You`) vs `assistant` (`Tyr`) messages inside `<ol class="transcript" role="log" aria-live="polite">`. Moves focus to newly appended assistant message headers (`[data-assistant-header]`) after live turns without stealing focus on initial load.
- **Expandable citation chips and safe rendering**: Groups citations with `product` before `policy` while preserving relative order. Each chip is a `<button type="button" [attr.aria-expanded]>`. All model/evidence text uses Angular text interpolation (no `[innerHTML]`). `safeCitationUrl` permits only `https:`, `http:`, and non-protocol-relative `/` paths; unsafe URLs (`javascript:`, `data:`, `//...`, `/\...`) render as inert plain text.
- **Inline recommendation cards**: Formats prices strictly from integer `priceCents` as USD (`$XX.XX`). Labels `kind === 'service'` items as `Fictional service` and `kind === 'product'` as `Product`. Renders `In stock` vs `Unavailable`, disables `Add to cart` when `!inStock`, and emits `tyr:product-open` (`{ productId }`) and `tyr:cart-add` (`{ productId, quantity: 1 }`).
- **Follow-up prompts and provenance**: Renders clickable `followUp` buttons emitting `tyr:turn-intent` (`{ message }`). Displays `message.preferencesApplied` badges (`Using your saved preference: ...`) and active `snapshot.preferences` chips with per-preference `Clear` buttons emitting `tyr:preference-clear` (`{ key }`).
- **Session, workflow, and error controls**: Provides `New chat` emitting `tyr:session-reset` (`{}`), a `collecting` workflow banner (`workflow.pendingQuestion`) synced to the composer placeholder, busy state (`Thinking…` + disabled composer controls), `notice` banner (`role="status"` for `info`, `role="alert"` for `warn`/`error`), and `Retry` button emitting `tyr:retry` (`{}`) for `warn`/`error`.
- **Angular Elements preservation**: Kept `tyr-assistant` custom element registration in `web/projects/assistant/src/main.ts` intact, with zero `HttpClient`, direct network calls, or routing.

## Draft-ownership contract for H07 (shell integration)

1. **Ownership**: `tyr-assistant` owns live composer text in an internal signal (`draftText`) and exposes optional `@Input() draft = ''` (getter/setter backed by `draftText`) so H07 can prefill text when needed (for example, `tyr:product-add-to-chat`). H07 does **not** need to mirror keystrokes back into `draft`.
2. **Submit (`tyr:turn-intent`)**: Submitting a non-empty trimmed message (via `Send` or `Enter` without `Shift`) emits `tyr:turn-intent` with `{ message }` and intentionally **does not clear** `draftText`. H07 should store its own `pendingTurnText` / `turnId` for `tyr:retry` (`{}`).
3. **Preservation during `busy` and `error`/`warn`**: Updating `snapshot` with `busy: true` or `notice.kind === 'error' | 'warn'` preserves `draftText` untouched—even on `409` conflict refetches where `snapshot.messages` grows with another tab's turn, or when an optimistic user message is rolled back.
4. **When draft clears**: `tyr-assistant` clears `draftText` **only** when:
   - The user clicks `New chat` (emitting `tyr:session-reset`),
   - `snapshot.sessionId` changes to a new session after initial load, or
   - A `snapshot` update arrives for the same `sessionId` with `!snapshot.busy`, `notice?.kind !== 'error' && notice?.kind !== 'warn'`, and the message/assistant turn count grows beyond the last committed non-busy baseline (turn succeeded).
5. **Initial load & `info` notices**: Initial `snapshot` hydration (`null` -> loaded session) and `notice.kind === 'info'` updates without new turns never clear `draftText`.
6. **H07 recommendation**: When H07 handles `tyr:product-add-to-chat`, set `assistantEl.draft = ...` to prefill the composer; do not bind `[draft]` to a reactive expression that re-evaluates to `''` on unrelated `snapshot` changes, or pass `draft` only when intentionally injecting text.

## Validation

All commands run in `C:\Users\zhangb8\mywork\Tyr-h06`:

- `pnpm run typecheck`: **passed** (all 3 Angular apps built in development config; `assistant` 1.18 MB raw)
- `pnpm run build:web`: **passed** (`assistant` production build: `main` 145.93 kB raw / 42.99 kB transfer, 0 CSS budget warnings; assembled `dist\site`)
- `node ..\node_modules\@angular\cli\bin\ng.js build assistant` (from `web/`): **passed** (`assistant` standalone production build: 145.93 kB raw / 42.99 kB transfer, CSS within 4 kB budget)
- `pnpm run test:web assistant`: **passed** (`1` test file, `8` Vitest + TestBed tests passed in `web/projects/assistant/src/app/app.spec.ts`)
- `git diff --check`: **passed** (exit code 0, no whitespace/conflict markers)

## Acceptance criteria

- Component build (`ng build assistant` / `build:web`): **pass**
- Typecheck (`pnpm run typecheck`): **pass**
- Component tests (`T14` — transcript, citations, no unsafe HTML, prices, service label, unavailable disabled cart, preference provenance/clear, follow-up/reset/retry, busy/notice/error/conflict, draft preservation): **pass**
- End-to-end live walkthrough (`T15`–`T18`): **blocked/deferred to H07** (requires integrated shell, API, harness, and DB)

## Known issues and skipped checks

- Full shell integration and Playwright walkthrough (`T15`–`T18`) depend on H03, H04, and H07 and were not run in this remote-only task.

## Contract/dependency changes requested

- None. Frozen `@tyr/shared` (`web/projects/shared/contracts.ts`) and `package.json` were left untouched.

## Evidence paths

- `web/projects/assistant/src/app/app.spec.ts`
- `docs/handoffs/H06-result.md`

## Next task that can start

- `H07` (once H03, H04, and H05 are complete and integrated with H06).
