# Testing

The quality gate. A phase is not complete until this file's definition of done passes.
Tests are written as part of the feature, not after it.

## 1. Test pyramid for this app

```
        /  E2E (few)          <- Playwright: the 5-8 critical journeys
       /   Integration        <- DRF API tests: endpoint + permissions + DB
      /    Service/unit       <- pytest: services, invariants, money, selectors
     /     Pure units         <- TS utils, zod schemas, formatters
```

- Most coverage sits at service/API level: that is where the invariants (money,
  stock, permissions, branch scoping) live.
- E2E is reserved for journeys whose failure would stop the business. Target list
  (expand only when the spec adds a journey):
  1. Reception books an appointment for a patient in their branch.
  2. Doctor records a finding and creates a treatment plan.
  3. Reception issues an invoice, takes a payment, prints the thermal receipt.
  4. Manager applies a discount (audit row exists) and processes a refund.
  5. Warehouse records a stock receipt and an issue; quantity ledger reconciles.
  6. A user from branch A cannot open a branch B patient (IDOR, also API-tested).
- Smoke checks in CI: app boots, migrations apply cleanly from an empty database,
  and the frontend builds type-strict.

## 2. What must be covered per phase

A phase closes only when its modules have:

| Layer | Required |
| --- | --- |
| Services | Every service function: happy path + each domain error it can raise + invariant tests (e.g. refund cannot exceed paid total; stock issue cannot drive quantity negative; imprest spend cannot exceed imprest balance) |
| API | Every endpoint: authenticated required, role allowed/denied, branch-scoped (IDOR test returns 404 cross-branch), input validation rejects unknown/bad fields, error shape matches ARCHITECTURE.md section 6 |
| Money flows | Whole-piaster exactness tests (no float drift), state machine tests (legal/illegal transitions), audit row asserted for payment/discount/refund/reversal |
| Stock | Ledger reconciliation test: sum(receipts) - sum(issues) = current quantity, per branch; min-level alert fires; deduction-mode setting switches behavior |
| Frontend | zod schema tests mirroring serializers; formatter tests (money, dates, Arabic strings); one component test per non-trivial form (submit + server field-error mapping) |
| E2E | The journeys touching the phase's modules |

## 3. Security tests (required, not optional)

- **IDOR test on every detail endpoint** (auto-scaffolded per resource): user with
  branch A scope GETs/PATCHes a branch B object -> 404.
- **Role matrix test**: for each module, a parametrized test walks the role x action
  matrix from `core/permissions.py` and asserts allow/deny. Adding a role fails the
  test until the matrix is updated.
- Warehouse role: serializer test proves price/profit fields are absent from its
  responses (not just hidden in UI).
- Auth: lockout after 5 failures; rate limit returns 429; session cookie flags
  (HttpOnly, Secure, SameSite) asserted in a settings test.
- Uploads: rejected extension spoof (magic-byte check), oversize rejection, and
  download authorization (other branch's x-ray -> 404).
- Validation: every write serializer rejects unknown fields and oversized strings.
- CSRF: session-auth write without token -> 403.

## 4. Backend test conventions

- pytest + factory fixtures (`factory_boy`); no shared mutable fixtures, each test
  builds its world.
- One test file per service/selector module plus `test_api_<resource>.py` per
  resource.
- Query-count assertions (`django_assert_num_queries`) on hot list endpoints.
- Time-sensitive logic (reminders, attendance) uses `freezegun`; never sleeps.
- External effects (Celery tasks) asserted via mocks at the boundary, not executed.

## 5. Frontend test conventions

- Vitest + Testing Library for units/components; no snapshot-mania (assert behavior
  and accessibility roles, not DOM dumps).
- API mocking via MSW at the HTTP layer so hooks/components test against realistic
  responses, including the error shape.
- RTL smoke: at least one test per new screen renders it in `dir="rtl"` and asserts
  no crash and key landmarks present.

## 6. Definition of done (per phase)

A phase cannot pass without all of the following:

1. Coverage per section 2 for the phase's modules, green in CI.
2. Security tests per section 3, green.
3. Migrations apply cleanly from an empty DB and from the previous phase's DB.
4. Lint/type gates: `ruff`/`mypy` (backend) and `tsc --noEmit`/eslint (frontend)
   clean.
5. Dependency audits run with no new unaddressed high/critical findings
   (SECURITY.md section 12).
6. The phase's screens pass the UI_UX.md section 6 checklist, with Arabic RTL
   browser screenshots in the PR.
7. The review checklist in CODE_REVIEW.md has been run by someone other than the
   author (human or a different agent) and is attached to the merge.
8. No skipped tests, no `pytest.skip`/`.only`/`.skip` left in the diff, no
   commented-out test blocks.
