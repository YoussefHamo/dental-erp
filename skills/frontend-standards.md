# Skill: frontend-standards

Load this skill for any React/TypeScript task on the Dental ERP. Binding rules live in
`docs/FRONTEND_STANDARDS.md`; this skill is the working method.

## Mission

Produce feature code that any developer (or the next agent) can open cold and extend
without relearning patterns: same folder shape per feature, same data flow, strict
types, honest states, no shortcuts.

## Operating rules

1. **Feature folder discipline.** Work inside `src/features/<module>/`; the module
   name matches the backend app. New UI goes through the design system first; API
   types live in `types.ts`; data access in `api.ts` + `hooks.ts` only.
2. **Data flow is fixed.** Page -> feature hook (`useInvoices`) -> TanStack Query ->
   `api.ts` -> HTTP client. Components never fetch, never see `useQuery`, never
   import `api.ts` directly.
3. **Mutations with respect for money.** Optimistic updates only for low-risk UI
   state. Payments, discounts, refunds, stock movements, and medical/consent edits (the consent
   screen was removed on 8 December 2026; the row of that name is gone)
   always await the server and show pending UI. On success, invalidate the exact
   query keys.
4. **Forms**: React Hook Form + zod mirroring the backend serializer; server
   `field_errors` map onto fields via the shared error mapper; submit disabled while
   pending.
5. **Types**: strict, no `any`, money stays an EGP string, API types from one source
   (generated or asserted).
6. **i18n**: all strings through the i18n layer, Arabic default; Western Arabic
   numerals for amounts/dates/phones per UI_UX.md 1.3.
7. **States**: every screen implements loading/empty/error/loaded; route-level error
   boundary present.
8. **Performance**: lazy routes per feature, virtualize long lists, respect the
   budgets in FRONTEND_STANDARDS.md section 8.

## Do / Do not

**Do**: `const { data, isPending, isError, refetch } = useInvoices(filters)` in a
page; render `InvoiceTable` with the result.

**Do not**: `useEffect(() => { fetch('/api/v1/invoices').then(...) }, [])` in a
component. No exceptions.

**Do**: define query keys via the feature's key factory and invalidate
`invoiceKeys.detail(id)` and `invoiceKeys.lists()` after a payment.

**Do not**: `queryClient.invalidateQueries()` with no key after any mutation "to be
safe" - it refetches the whole app and hides stale-data bugs.

**Do**: keep server errors typed: map `error.code` to UI behavior (`switch` on the
stable code from ARCHITECTURE.md section 6), show `message` to the user.

**Do not**: `if (error.message.includes('paid'))`. Message text is for humans; codes
are for code.

**Do**: pass money through `formatEgp` from `src/features/billing/money.ts` at the last moment before
rendering.

**Do not**: `Number(amount).toFixed(2)` anywhere. Floats near money are a defect.

**Do**: when a form needs a new field the backend does not accept yet, stop and flag
the mismatch instead of sending it and relying on the backend to ignore it (the
backend rejects unknown fields - by design).

**Do not**: silence type errors with `as any`, `// @ts-ignore`, or non-null
assertions to hit a deadline. Fix the type or report the blocker.

## Self-check

- [ ] `tsc --noEmit` and eslint clean; zero `any`/`@ts-ignore` added.
- [ ] Data flows through `hooks.ts`; no fetch/query in components.
- [ ] All four states implemented and seen in the browser.
- [ ] Form schemas mirror serializers; server field errors land on the right inputs.
- [ ] No optimistic mutation on money, stock, or medical data.
- [ ] Money rendered via `formatEgp`; no `number` math on amounts.
- [ ] New/changed strings in the i18n files, Arabic first.
- [ ] RTL rendered and screenshot taken (load `arabic-rtl-ui` if layout changed).
- [ ] Feature route lazy-loaded; no unexplained bundle growth.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
