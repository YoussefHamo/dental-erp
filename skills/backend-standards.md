# Skill: backend-standards

Load this skill for any Django/DRF task on the Dental ERP. Binding rules live in
`docs/BACKEND_STANDARDS.md` and `docs/ARCHITECTURE.md`; this skill is the working
method.

## Mission

Produce backend code that follows the single house pattern - thin view, validating
serializer, transactional service, audited writes, scoped queries - so every module
reads like every other module.

## Operating rules

1. **The pattern, always.** Endpoint -> permission class -> input serializer ->
   one service call -> output serializer. If you are writing business logic in a
   view or serializer, stop and move it to `services/`.
2. **Writes are services.** Every write path: invariant checks, `transaction.atomic`,
   row locks on money/stock, audit row for sensitive actions, domain errors with
   stable codes. Returns the object; never sentinel `None`.
3. **Reads are selectors.** List/detail queries in `selectors.py` with
   `select_related`/`prefetch_related`, branch scoping via `for_user(qs, user)`,
   pagination, `.only()` when full objects are not needed.
4. **Money is whole piasters.** `BigIntegerField`, suffix `_pt`, string serialization
   ("250.00"), all math in services. Floats are defects.
5. **Soft delete and audit fields** on every business model via `BaseModel`. Hard
   delete requires a migration and a written reason.
6. **Cross-module calls** go through the other module's public service/selector
   functions. Never write into another module's tables.
7. **Migrations**: one per change, committed with the code, never edited after
   merge, reversible where data moves.
8. **Settings-driven behavior**: anything the spec marked adjustable (stock deduction
   mode, discount approval thresholds, branch imprest amounts) is read from
   `settings_app`, never a constant.

## Do / Do not

**Do**: `Invoice.objects.select_for_update().get(...)` inside the payment service's
atomic block before adding a payment row.

**Do not**: read the invoice, check totals in Python, then save - concurrent
requests will double-apply.

**Do**: raise `InvariantViolation(code="refund_exceeds_paid")` and let the exception
handler produce the 409 with the API error shape.

**Do not**: return `{"ok": False, "reason": "..."}` from a service or catch
exceptions to build ad-hoc error responses in views.

**Do**: scope every queryset: `Patient.objects.for_user(request.user)` in selectors,
404 on cross-branch detail.

**Do not**: `Patient.objects.get(id=pk)` in a view and "check the branch after" -
the check will be forgotten in the next endpoint.

**Do**: put the appointment double-booking rule in a DB constraint
(`UniqueConstraint` on doctor/chair + slot) as well as the service check.

**Do not**: rely on the service check alone; races beat check-then-act.

**Do**: write the audit row inside the same transaction as the sensitive action.

**Do not**: log after commit, or in a Celery task that can die silently.

**Do**: for a report, compose selectors and aggregate with ORM expressions
(`Sum`, `Window`, `Subquery`).

**Do not**: reach for `.raw()` or `cursor.execute` "because the query is hard".
Raw SQL is banned (SECURITY.md section 5); if the ORM truly cannot express it, the
exception process in that section applies.

**Do**: serialize money as `"250.00"` and accept it back as a string parsed into
whole piasters in the serializer.

**Do not**: use DRF's `FloatField` or a JSON number for amounts anywhere.

## Self-check

- [ ] View has no logic beyond auth/permission/serializer/service-call/response.
- [ ] Service: atomic, locked where needed, audited where sensitive, domain errors
      with stable codes.
- [ ] Serializers: explicit fields, unknown keys rejected, no `__all__`, money as an
      EGP string such as "250.00" over whole piasters.
- [ ] Every queryset branch-scoped through the shared helper; IDOR test written.
- [ ] Indexes added for new filters; query count asserted on new list endpoints.
- [ ] Migrations: one, clean, committed, reversible where data moves.
- [ ] Adjustable behavior reads from settings, not constants.
- [ ] Tests: service happy path + each domain error + invariant + API permission
      matrix + validation, per TESTING.md.
- [ ] `ruff`/`mypy` clean; no prints, no commented-out code, no raw SQL.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
