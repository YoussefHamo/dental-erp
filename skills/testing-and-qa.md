# Skill: testing-and-qa

Load this skill for writing tests, verifying a fix, or closing a phase of the Dental
ERP. Binding rules live in `docs/TESTING.md`; this skill is how to get a phase
honestly to "done".

## Mission

Tests prove behavior, not coverage numbers. Your job is to make it hard for the
system to silently lose money, leak a record across branches, double-book a chair, or
drift a stock ledger - and to keep the gate in TESTING.md section 6 honest.

## Operating rules

1. **Test at the level of the invariant.** Money and stock invariants: service tests
   with concurrency in mind. Permissions: API tests. Validation: serializer tests.
   Formatting: unit tests. E2E: only the critical journeys listed in TESTING.md
   section 1.
2. **Every endpoint gets the security trio**: unauthenticated rejected, wrong role
   denied, wrong branch 404 (IDOR). Scaffold these per resource; they are cheap and
   catch the worst bugs.
3. **Money tests are exactness tests**: whole-piaster assertions (`250_00` is
   `"250.00"`, never a float) on invoice totals, refund caps, imprest
   balances. Assert the audit row exists and its before/after is correct.
4. **Stock ledger reconciliation**: after any movement test, sum the ledger and
   compare to the stored quantity, per branch. A drift means the service is wrong.
5. **Settings-driven behavior**: test both values of every toggle (e.g. stock
   deduction mode manual vs automatic) so a settings change never silently changes
   behavior.
6. **Frontend**: MSW-mocked API including the error shape; forms assert server
   field errors land on inputs; RTL render smoke per new screen.
7. **No flaky tests**: freezegun for time, no sleeps, no ordering dependence, no
   network. A flaky test is quarantined and fixed, never re-run until green.
8. **Phase closure**: walk TESTING.md section 6 line by line and paste the result.
   "Almost done" is not done; the open items are reported, not elided.

## Do / Do not

**Do**: write the failing test for a bug before fixing it, and keep it after.

**Do not**: fix the bug and "verify manually" - the regression returns next phase.

**Do**: test the state machine's illegal transitions (refund a reversed invoice,
complete a cancelled appointment) and assert the stable error codes.

**Do not**: only test the happy path through each state.

**Do**: assert query counts on hot list endpoints (patients search, appointment day
view, stock items list).

**Do not**: ship an N+1 and discover it when branch 6 has real data.

**Do**: build each test's data with explicit overrides rather than a shared default
(an invoice with `total_pt=50_000` - piasters, as the row stores them).

**Do not**: build god-fixtures where every test shares a mutated world.

**Do**: for E2E, keep selectors stable via roles/labels (`getByRole('button',
{name: /pay/i})`), which doubles as an accessibility check.

**Do not**: chain CSS selectors through layout classes; layout refactors should not
break journeys.

**Do**: when a test is impossible to write because the code is not testable, refactor
the code toward the house pattern first.

**Do not**: mock half the ORM to force a test onto a service that does everything in
a view.

## Self-check

- [ ] New behavior has tests at the right layer, including failure modes.
- [ ] Security trio present for every endpoint I touched.
- [ ] Money/stock/audit assertions are exact, not "truthy".
- [ ] Both settings values tested where behavior is configurable.
- [ ] CI green: pytest, vitest, tsc, ruff/mypy, audits.
- [ ] No skips, no `.only`, no commented-out tests in the diff.
- [ ] For phase closure: TESTING.md section 6 checklist completed and attached;
      open items reported explicitly.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
