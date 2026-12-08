# Frontend Standards (React + TypeScript)

Binding rules for all frontend code. Visual rules live in `docs/UI_UX.md`; this file is
about code structure, data, and correctness.

## 1. Stack choices (fixed)

- React 18+ with TypeScript in `strict` mode. `noUncheckedIndexedAccess` on.
- Build: Vite.
- Data fetching and server state: TanStack Query. No hand-rolled fetch-in-effect.
- Forms: React Hook Form + zod schemas.
- Client state (the little that remains): React context or Zustand for UI-only state
  (modals, sidebar, locale). Server data never lives in global client state.
- Routing: React Router, one route module per feature.
- Styling: CSS custom properties from the design tokens (UI_UX.md) consumed by
  scoped CSS Modules or a utility layer chosen at bootstrap; record the choice in
  ARCHITECTURE.md. No inline `style={{}}` except truly dynamic values.
- i18n: Arabic (`ar`) is the default locale; English (`en`) optional. All user-facing
  strings go through the i18n layer; zero hardcoded strings in components.

## 2. Folder structure

Feature folders mirror backend modules (ARCHITECTURE.md 3.3):

```
src/features/billing/
  api.ts          # typed client functions + TanStack Query keys for this feature
  types.ts        # generated or hand-written types mirroring API serializers
  hooks.ts        # useInvoices(), useIssueInvoice() - the only place components touch queries
  components/     # feature-specific components
  pages/          # route-level screens
```

Rules:
- Components import data only through `hooks.ts`; they never call `api.ts` directly
  and never see a raw `useQuery`.
- Nothing in `features/` imports another feature's components. Shared UI lives in
  `src/design-system/` only.
- `src/lib/` holds the HTTP client, money/date/Arabic-numeral formatting, and print
  helpers. Pure functions, unit-tested.

## 3. TypeScript and API typing

- One source of truth per API type: either generated from the DRF schema
  (openapi-typescript; preferred once the schema is stable) or hand-written in
  `types.ts` with a test asserting the shape against a recorded API response.
- `any` is banned in feature code; `unknown` plus narrowing at boundaries.
- Money arrives as an EGP string (BACKEND_STANDARDS.md section 3) and stays that
  string for display; arithmetic goes through integer piasters (`toPiasters` /
  `fromPiasters` in `features/billing/money.ts`), never a JS `number` and never a
  decimal library.

## 4. Data fetching

- Query keys are factory functions per feature: `invoiceKeys.list(filters)`,
  `invoiceKeys.detail(id)`. Filters are part of the key. No stringly-typed keys
  scattered in components.
- Mutations: `useMutation` in `hooks.ts`; on success, invalidate the exact affected
  keys (not a blanket `invalidateQueries()` with no filter).
- Optimistic updates allowed for low-risk UI state (e.g. rescheduling an appointment
  drag). **Never** optimistic on money (payments, discounts, refunds), stock
  movements, or consent/medical record edits (the consent screen was removed on 8 December
  2026; the row of that name is gone): those wait for the server and show a
  pending state.
- Polling only where the product needs it (e.g. queue screens), with sensible
  intervals (>= 15s) and `refetchOnWindowFocus` off for heavy lists.

## 5. Forms and validation

- Every form has a zod schema that mirrors the backend input serializer's rules
  (required, formats, ranges). When they disagree, the backend wins and the frontend
  schema is updated - note it in the PR.
- Server field errors map back onto the form fields using the API error shape's
  `field_errors` (ARCHITECTURE.md section 6); unknown error codes show the generic
  error banner with the trace id.
- Submit buttons disable while pending; double-submit must be impossible.
- Dates and times are captured in the branch timezone and sent as ISO with offset;
  never send `Date.now()`-style epoch or ambiguous local strings.

## 6. Error, loading, and empty states

Every screen defines all four states explicitly; a screen missing any state is not
done:

1. **Loading**: skeleton matching the final layout (no spinners-only pages; a spinner
   is fine inside a card).
2. **Empty**: a designed empty state with the next action (e.g. "No appointments
   today - Book one"), in Arabic, not a blank table.
3. **Error**: inline retry for list failures; the generic banner + trace id for 5xx.
   Error boundary per route so one broken feature cannot white-screen the app.
4. **Loaded**: the content.

## 7. Accessibility baseline

- Semantic HTML first: buttons are `<button>`, rows that act are focusable, tables
  are tables. No divs with onClick pretending to be controls.
- Keyboard: every interactive element reachable and operable by keyboard; focus is
  visible (the design tokens include a focus ring; never `outline: none` without a
  replacement); modals trap and restore focus; ESC closes overlays.
- Forms: every input has a programmatic `<label>`; errors are announced
  (`aria-describedby` + `aria-invalid`).
- Contrast: text/background pairs must pass WCAG AA (4.5:1 normal text, 3:1 large).
  The liquid glass button treatment has explicit contrast limits - see UI_UX.md
  section 4; those limits are binding.
- Screen reader: page titles update per route; live regions for async status changes
  (e.g. "payment recorded").
- RTL is not an accessibility afterthought: it is the default layout (see
  `skills/arabic-rtl-ui.md` and UI_UX.md section 5).

## 8. Performance budgets

- Initial route JS: <= 250 KB gzipped app shell; each feature lazy-loaded so no
  feature's code loads before its route is visited.
- Interaction: route transitions feel instant; any data wait shows a skeleton within
  100 ms of navigation.
- Lists virtualize beyond ~100 rows (appointment/day views, patient search results).
- Images (x-rays thumbnails, avatars) are sized, lazy-loaded, and never shipped
  full-resolution into a list.
- Bundle check runs in CI; a PR that grows the shell beyond budget must justify or
  split.

## 9. Component API rules

- Props are explicit and minimal; no prop drilling past two levels (lift state or use
  a feature-level context).
- A component either renders data it is given (presentational, lives in
  `design-system/` or `components/`) or owns a screen's composition (page).
  Presentational components have no data fetching.
- Variant props instead of boolean soup: `variant="primary" | "ghost" | "danger"`,
  not `primary? danger? outline?`.
- No component reaches outside its folder for styles; tokens only
  (`var(--space-4)`), no magic pixel values repeated across files.
- Every design-system component has: keyboard support, RTL correctness, a story or
  demo page entry, and a one-line a11y note.

## 10. Definition of a clean review (frontend)

A frontend change is review-clean when:
1. Data flows through `hooks.ts`; no fetch-in-component, no server data in global
   state.
2. All four screen states exist; errors use the shared error mapping.
3. zod schema mirrors the backend; server field errors land on fields.
4. `strict` TS passes with no `any`; money never a `number`.
5. a11y: labels, keyboard, focus, contrast checked against UI_UX.md.
6. RTL verified in the browser (screenshot in the PR for any new screen).
7. Performance: feature code-split; no budget regression unexplained.
