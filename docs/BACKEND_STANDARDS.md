# Backend Standards (Django + DRF)

Binding rules for all backend code. The pattern below is deliberately repetitive: every
module looks the same, so a developer (or agent) who knows one module knows them all.

## 1. Project and app structure

- Layout per app: `models.py`, `api/` (views, serializers, urls), `services/`,
  `selectors.py`, `tests/` (see ARCHITECTURE.md section 3). No logic in `__init__.py`,
  no `utils.py` dumping grounds.
- One resource family per view file; one serializer class per input and per output.
- Settings split: `base/dev/test/prod`. Nothing environment-specific outside
  `config/settings/`.

## 2. Models

- Every business model inherits `core.models.BaseModel`:
  `id` (bigint PK), `created_at`, `updated_at`, `created_by`, `updated_by`,
  `is_deleted`, `deleted_at`, `deleted_by`. Soft delete is the only delete; the
  `delete()` method is overridden to set flags, and the default manager filters
  `is_deleted=False`. Hard delete requires a migration and a reason.
- Every business model has `branch = FK(core.Branch, db_index=True)` and
  `center` is reached through `branch.center`; do not duplicate `center` FKs except
  where a hot query justifies it (document why).
- Field rules:
  - `null=True` only when the absence of a value is meaningful; never both
    `null=True` and `blank=True` on string fields (use `""` for empty).
  - Choices as `TextChoices`/`IntegerChoices` enums on the model, not loose strings.
  - `db_index=True` on every FK and every field filtered in list endpoints.
  - `unique_together` / `UniqueConstraint` for real uniqueness (e.g. appointment
    slot), not "handled in code".
- Model methods are tiny (`__str__`, computed display properties). No writes, no
  cross-module logic in model methods - that is the service layer's job.
- Migrations: one per change, committed with the code, never edited after merge
  (ARCHITECTURE.md section 7).

## 3. Serializers: the validation boundary

- Every write endpoint defines an explicit input `Serializer` (or `ModelSerializer`
  with `fields` listed, never `exclude` and never `fields = "__all__"`).
- Unknown input keys are rejected. Read-only fields are never accepted from input.
- Field validation (`validate_<field>`) checks shape; cross-field and business-rule
  checks that touch the database live in the service, not the serializer.
- Output serializers are separate classes (`*OutSerializer`) so a write serializer
  never leaks fields by accident.
- Money serialized as an EGP string (e.g. `"250.00"`), never as a JSON number and
  never as a float: the row holds whole piasters. The frontend formats for display.

## 4. Service layer

- Location: `apps/<module>/services/<topic>.py`, plain functions, first arg usually
  the acting user: `issue_invoice(*, user, patient, items, ...) -> Invoice`.
- A service function owns one use case: it checks permissions that depend on state
  (role checks already happened in the view), enforces invariants, performs all
  writes inside `transaction.atomic()`, writes audit rows, and returns the object.
- Views call exactly one service per request. Services may call other modules'
  services (ARCHITECTURE.md 3.2); services never call serializers or views.
- Domain errors: raise `core.errors.DomainError` subclasses with a stable `code`
  (ARCHITECTURE.md section 6); never return `None`/sentinel for failure.
- Side effects (notifications, reminder scheduling) go through `on_commit` callbacks
  or Celery tasks, never inline before the transaction commits.

## 5. Transactions and concurrency

- Any request that writes more than one row uses `transaction.atomic()` in the
  service. One atomic block per service call, as small as possible.
- Money and stock invariants use row locking: `select_for_update()` on the invoice /
  stock ledger row inside the transaction. Never rely on "the UI won't send two".
- Uniqueness under concurrency is enforced by DB constraints, not by check-then-act.

## 6. Money

- `BigIntegerField` in whole piasters for all amounts (suffix `_pt`); the currency is
  EGP for phase 1, stored as a `CharField(3)` defaulting to `"EGP"` on every money
  row so resale/multi-currency is not blocked (per-center currency is a settings
  value).
- **No float anywhere near money**: no `FloatField`, no `float()` casts, no
  arithmetic in serializers or views. All money math in services, in whole piasters.
- Line items store `unit_price` and `quantity`; totals are computed and stored
  (denormalized) on the invoice with a service-side recomputation check, so reports
  never sum floats and historical rows survive price-list changes.
- Refunds/reversals are new rows referencing the original (SECURITY.md section 7).

## 7. Soft delete and audit fields

- Deleting a business record = setting `is_deleted`, `deleted_at`, `deleted_by` via a
  service function that also writes the audit row. The `delete()` queryset method is
  disabled project-wide (custom queryset raises).
- List endpoints never return deleted rows; detail endpoints return 404 for them.
- `created_by`/`updated_by` are set in the service layer from the acting user,
  never from request payloads.

## 8. Query performance rules

- **N+1 is a bug.** List endpoints must use `select_related` (FK) and
  `prefetch_related` (reverse/M2M) so the endpoint runs a bounded number of queries
  (rule of thumb: under 10). Tests assert query counts on hot endpoints
  (TESTING.md).
- Every list endpoint paginates (cursor or page-number; default page size 50, max
  200). No unbounded `.all()` serialization.
- Indexes: every FK, every field in a filter/order of a list endpoint, and composite
  indexes matching real query patterns (e.g. `(branch, appointment_date)`).
- Reports and search endpoints use `selectors.py` with explicit `.only()`/`.values()`
  when full objects are not needed. No raw SQL (SECURITY.md section 5).
- Large exports run as background jobs (ARCHITECTURE.md section 8), never in-request.

## 9. API conventions

- REST over `/api/v1/`, plural nouns, verbs only for true actions
  (`POST /api/v1/invoices/{id}/refund/`).
- List responses: `{results: [...], next: <cursor|null>}`. Detail: the object. Errors:
  the shape in ARCHITECTURE.md section 6.
- Filtering by explicit query params (`?branch=`, `?date_from=`), whitelisted in the
  view; no open-ended `?q=` passing strings into filters without a whitelist.
- Dates/times ISO-8601 with timezone; server stores UTC; the branch's timezone
  (Africa/Cairo) is a display concern handled by the frontend and by print templates.

## 10. Definition of a clean review (backend)

A backend change is review-clean when:
1. Structure matches section 1 (view thin, serializer validating, service writing).
2. Every new/changed endpoint has: permission class, branch scoping, input
   serializer, tests including the IDOR case.
3. Money touched? Whole piasters confirmed, state machine respected, audit row written.
4. Query counts considered; indexes added for new filters.
5. Migrations minimal, reversible where data moves.
6. No raw SQL, no floats, no `__all__`, no hard delete, no swallowed exceptions,
   no `print`/debug logging of PII.
7. Tests pass in CI including the new ones.
