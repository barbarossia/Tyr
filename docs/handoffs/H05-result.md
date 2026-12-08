# H05 result — Build the catalog remote

- **Task:** H05: Build the catalog remote
- **Owner:** H05 catalog remote agent
- **Base SHA:** `0ab5b44786073feb7426797c371b0ce929f6f2eb`
- **Result SHA:** `d63dea03558708daf918985c0d9c15a04f98fa0c` (catalog implementation commit on `agent/tyr-h05-catalog`, followed by this handoff report commit)
- **Branch:** `agent/tyr-h05-catalog`
- **Status:** complete
- **Prerequisite commits/reports checked:**
  - `0ab5b44786073feb7426797c371b0ce929f6f2eb` (`chore: configure Angular Vitest unit-test runner for Wave 2`)
  - `19bb824` (`feat: freeze v1 contracts and add buildable foundation (H00/H01)`)
  - `docs/handoffs/H00-result.md`, `docs/handoffs/H01-result.md`
  - `web/projects/shared/contracts.ts`

## Changed paths

- `web/projects/catalog/src/app/app.ts`
- `web/projects/catalog/src/app/app.html`
- `web/projects/catalog/src/app/app.css`
- `web/projects/catalog/src/app/app.spec.ts`
- `docs/handoffs/H05-result.md`

`web/projects/catalog/src/main.ts` (`tyr-product-grid` Angular Element registration) and `web/projects/shared/contracts.ts` remain intact and unmodified.

## Behavior delivered

- Implemented `App` (`tyr-catalog-root` / `<tyr-product-grid>`) implementing frozen `CatalogProps` (`products`, `selectedProductId`, `loading`) using signal-backed `@Input()` getters/setters compatible with zoneless Angular Elements property assignment and `TestBed` input binding.
- Rendered accessible product and fictional service cards with:
  - Distinct kind badges (`Product` vs `Fictional service · No appointment booked`) and readable category/species labels.
  - Authoritative USD formatting from integer `priceCents` via `formatUsdCents` (integer dollar/cent math, e.g. `1999` → `$19.99`, `2000` → `$20.00`).
  - Availability indicator (`Available` vs `Currently unavailable`) and disabled `Add to cart` control when `!product.inStock`.
- Implemented item detail panel when `selectedProductId` matches an item in `products`, showing full summary, species, category, item kind, preview alt description, explicit non-booking disclaimer for `kind === 'service'`, integer `1..99` quantity selector, `Add to cart`, and `Ask assistant` controls. Also renders a `role="status"` notice if a non-null `selectedProductId` is absent from the loaded `products`.
- Added accessible client-side display filter controls (Type, Category, Species, and `Reset view filters`) over the loaded `products` array without mutating props or calling any API; defaults to unfiltered so all shell-supplied items render immediately.
- Added accessible `role="status"` loading and empty states, `:focus-visible` outlines, reduced-motion support, and CSS well within Angular's `4kB` warning budget (`0` style budget warnings).
- Dispatched composed, bubbling `CustomEvent`s from the host `ElementRef`:
  - `tyr:product-open` with `{ productId }`
  - `tyr:product-add-to-chat` with `{ productId }`
  - `tyr:cart-add` with `{ productId, quantity }` (clamped to integer `1..99` and guarded against `!inStock`).
- Added 10 Vitest + Angular TestBed unit tests in `web/projects/catalog/src/app/app.spec.ts` verifying price formatting, loading/empty states, physical vs fictional service labels, unavailable controls, detail view rendering, composed/bubbling `CustomEvent` payloads, local display filtering, property-assignment updates, and safe text escaping (no `[innerHTML]`).

## Interface and wiring notes for H07

1. **Element & Props (`CatalogProps`):**
   - Custom element tag: `<tyr-product-grid>` (registered in `web/projects/catalog/src/main.ts`).
   - Bind props as DOM element properties (not HTML attributes):
     - `el.products = catalogItems` (`CatalogItem[]`)
     - `el.selectedProductId = selectedId` (`string | null`)
     - `el.loading = isLoading` (`boolean`)
2. **Events (`TyrEvents`):**
   - Listen on `<tyr-product-grid>` (or an ancestor) for:
     - `'tyr:product-open'` → `event.detail` is `{ productId: string }`. Navigate to `/catalog/:id` (or update `selectedProductId` + fetch authoritative item details if not already in `products`).
     - `'tyr:product-add-to-chat'` → `event.detail` is `{ productId: string }`. Pin item chip into the assistant composer/draft.
     - `'tyr:cart-add'` → `event.detail` is `{ productId: string; quantity: number }` (always integer `1..99` for in-stock items; shell should still validate against authoritative catalog state per `docs/contracts/v1.md`).
3. **API filtering ownership & optional future event note:**
   - Because `CatalogProps` does not include server filter state and `TyrEvents` does not define a filter-change event, H05 keeps API filtering in the shell (`GET /api/v1/catalog/products?...`) and provides only client-side display filters over `products`.
   - If H07 renders server-side species/category/kind/budget controls in the shell above `<tyr-product-grid>`, everything works with the frozen contract as-is. If H07 later prefers the remote itself to drive API queries, a coordinated additive event (e.g., optional `'tyr:catalog-filter-change'`) in `web/projects/shared/contracts.ts` would be needed.

## Validation

All commands run in `C:\Users\zhangb8\mywork\Tyr-h05` (Windows, Node 24, pnpm 10.28.0):

- `pnpm run typecheck` → **passed** (exit code 0; `shell`, `assistant`, and `catalog` compiled cleanly)
- `pnpm run build:web` → **passed** (exit code 0; `catalog` production bundle `main-DQTOC6UV.js` `140.59 kB` raw / `41.30 kB` estimated transfer, under 90 KB gzip budget; zero CSS budget warnings; assembled into `dist/site`)
- `node ..\node_modules\@angular\cli\bin\ng.js build catalog` (from `web/`) → **passed** (exit code 0; note `pnpm --dir web exec ng build catalog` fails with `ERR_PNPM_RECURSIVE_EXEC_NO_PACKAGE` because `web/` has no `package.json`)
- `pnpm run test:web catalog` → **passed** (exit code 0; `1` test file, `10` tests passed in Vitest)
- `git diff --check` → **passed** (exit code 0; no whitespace/conflict-marker issues)

## Acceptance criteria

- Independent remote build (`catalog`): **pass**
- Component tests for cards, detail props, authoritative prices, unavailable-item controls, service labels, typed event payloads, and safe text escaping (T25): **pass**
- Live shell/API integration and Playwright walkthrough: **deferred to H07** (expected per execution wave schedule)

## Known issues and skipped checks

- `pnpm --dir web exec ng build catalog` cannot be used directly because `web/` does not contain a `package.json`; use `pnpm run build:web` from repo root or invoke `@angular/cli` from `web/`.
- End-to-end integration with the shell, live API, and Playwright remains out of H05 scope and owned by H07.

## Contract/dependency changes requested

- None required for H05. Optional non-breaking shell filter event noted above for H07 consideration only if shell-owned filter UI is not kept in the shell.

## Evidence paths

- `web/projects/catalog/src/app/app.ts`
- `web/projects/catalog/src/app/app.html`
- `web/projects/catalog/src/app/app.css`
- `web/projects/catalog/src/app/app.spec.ts`
- `docs/handoffs/H05-result.md`

## Next task that can start

- `H07` (once `H03`, `H04`, and `H06` are also integrated).
