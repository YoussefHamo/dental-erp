# Architecture

Scope: the technical shape of the system. Product behavior (what a screen shows, what a
role can do in the business sense) comes from the Notion spec; this document defines
where that behavior lives in code.

## 1. System shape

- **Modular monolith.** One Django project, one PostgreSQL database, one deployable
  backend, one React SPA frontend. No microservices.
- **One center, 6 branches.** Every business record belongs to a branch. Resale to
  other centers later means the schema carries a `Center` level above `Branch` from day
  one (see 2.3), but no multi-center product features are built until the spec calls
  for them.
- **API-first.** The React app talks to the backend only through a versioned REST API
  (`/api/v1/`). Django templates render nothing user-facing except print layouts
  where the spec requires server-side print (see 8).

## 2. Module map

Each module is a Django app under `backend/apps/` and a feature folder under
`frontend/src/features/`. Modules communicate through service functions, never through
each other's models directly (read-only FK references are allowed; see 3.2).

| Module | App name | Owns |
| --- | --- | --- |
| Patients | `patients` | Patient identity, medical history, medical file attachments index |
| Appointments | `appointments` | Booking, schedule, chair/doctor calendar, reminders |
| Chart & treatment plans | `charting` | Odontogram, findings, diagnoses, treatment plans, per-tooth status |
| Billing | `billing` | Invoices, payments, discounts, refunds, reversals, receipts |
| Insurance | `insurance` | Insurance companies, patient policies, claims, approvals |
| Lab | `lab` | Lab orders to external/internal labs, status tracking, lab costs |
| Stock | `stock` | Items, branch stores, cash imprest, quantity ledger, counts, alerts |
| Expenses | `expenses` | Branch and center expenses, supplier payments |
| HR & attendance | `hr` | Staff profiles, shifts, attendance, leave, payroll inputs |
| Reports | `reports` | Read-only reporting endpoints over other modules' data |
| Settings | `settings_app` | Center/branch configuration, feature flags, per-center settings |
| Core (shared) | `core` | Users, roles, branches, audit log, files, notifications primitives |

### 2.1 Stock module note (from the closed spec)

The stock design is settled in the spec: per-branch cash imprest, a quantity ledger
alongside the money ledger, receipts/issues recorded by the store role, periodic
counts with variance reports, minimum-level alerts, and a per-center **deduction
mode** setting (manual issue vs automatic consumption per procedure). The deduction
mode lives in `settings_app` and `stock` reads it; `stock` never hardcodes a mode.

### 2.2 Reports is read-only

`reports` has no models that store business facts. It queries other modules through
their service layer or read-only querysets. If a report needs a number that no module
can produce, that is a spec gap: stop and raise it, do not invent a figure.

### 2.3 Tenancy-ready shape

- `Center` (1) -> `Branch` (N) -> all business records (FK `branch`, `db_index=True`).
- All request-scoped queries filter by the user's allowed branches (see SECURITY.md
  section 4). No queryset anywhere returns cross-branch data for a branch-scoped user.
- Do not build tenant onboarding, per-tenant billing, or schema-per-tenant. The
  `Center` FK keeps resale open without paying for multi-tenancy now.

## 3. Folder layout

### 3.1 Backend

```
backend/
  config/                  # Django project: settings/, urls.py, wsgi/asgi
    settings/
      base.py
      dev.py
      test.py
      prod.py
  apps/
    core/
      models.py            # User, Role, Branch, Center, AuditLog, FileAttachment
      permissions.py       # DRF permission classes (role + branch scope)
      services/            # one file per service, plain functions
      api/                 # views/, serializers/, urls.py (per app)
      selectors.py         # read queries (querysets used by APIs/reports)
      tests/
    patients/ ...          # same internal layout per app
  requirements/
    base.txt dev.txt prod.txt
```

Rules:
- One app per module from the table in section 2. No "utils" app and no `misc.py`.
- Inside an app: `models.py`, `api/` (DRF views + serializers), `services/` (writes),
  `selectors.py` (reads), `tests/`.
- Views contain no business logic. Serializers validate input. Services perform
  writes inside transactions. Selectors return read querysets.

### 3.2 Cross-module access

- Writes into another module's tables: **forbidden**. Call that module's service
  function (e.g. `billing` calls `stock.services.consume_for_procedure(...)`).
- Reads: use the other module's `selectors.py` functions. Direct import of another
  app's model is allowed only for FK definitions and joins in selectors.
- If a call would create a cycle, the dependency direction is wrong; the lower module
  emits a domain event or the caller composes two service calls in the API layer.

### 3.3 Frontend

```
frontend/
  src/
    app/              # router, providers, query client, auth context
    design-system/    # tokens, primitives, components from docs/UI_UX.md
    features/
      patients/
        api.ts        # typed API client functions for this feature
        components/
        pages/
        hooks.ts
        types.ts
      appointments/ ...
    lib/              # http client, formatting (money, dates, Arabic numerals), print
    i18n/             # ar (default) and en resources, RTL helpers
    styles/
```

Rules:
- Feature folders mirror backend modules one-to-one. Shared UI lives only in
  `design-system/`; nothing in `features/` imports another feature's components.
- Cross-feature data comes through the other feature's exported `api.ts` client.

## 4. Request flow (write path)

1. React page -> feature `api.ts` -> `POST /api/v1/<module>/...` (JSON, CSRF header).
2. DRF view: authentication, then permission class (role + branch scope).
3. Serializer validates shape and field rules; rejects unknown fields.
4. View calls exactly one service function.
5. Service: business rules, invariants, `transaction.atomic()` around all writes,
   audit-log entry for sensitive actions, returns a domain object or raises a domain
   error.
6. View maps the result (or error) through a serializer to the API error shape.
7. Frontend: TanStack Query mutation, optimistic UI only where safe (never money).

## 5. Naming conventions

| Thing | Convention | Example |
| --- | --- | --- |
| Django app | singular snake_case | `patients`, `billing` |
| Model | singular PascalCase | `TreatmentPlan`, `StockMovement` |
| DB table | default Django `<app>_<model>` snake | `billing_invoice` |
| API path | plural kebab under `/api/v1/` | `/api/v1/treatment-plans/` |
| API field | snake_case JSON | `branch_id`, `unit_price` |
| Service function | verb_object | `issue_invoice`, `record_stock_receipt` |
| React component | PascalCase file per component | `InvoiceTable.tsx` |
| Frontend feature dir | same as backend app name | `features/billing/` |
| CSS/token | kebab-case | `--color-surface-mint` |

## 6. Error handling and API error shape

- Domain errors: each service raises subclasses of `core.errors.DomainError`
  (`ValidationFailed`, `PermissionDeniedForRole`, `InvariantViolation`,
  `NotFoundInBranch`). Never leak `IntegrityError` or tracebacks to the API.
- One exception handler (DRF `EXCEPTION_HANDLER` in `core`) maps every error to:

```json
{
  "error": {
    "code": "invoice_already_paid",
    "message": "Cannot refund a fully reversed invoice.",
    "field_errors": {"amount": ["Must not exceed the paid total."]},
    "trace_id": "6f1c..."
  }
}
```

- `code`: stable snake_case machine code; the frontend switches on it, never on
  `message` text. `message` is human text in the request's language (ar default).
- HTTP status from error class: 400 validation, 403 permission, 404 not found in
  scope, 409 invariant conflict, 429 rate limited, 500 unexpected.
- Every 5xx logs with `trace_id`; the frontend shows the generic message plus the
  trace id for support.

## 7. Versioning, environments, migrations

- API versioned by URL prefix (`/api/v1/`). A breaking change creates `v2`; `v1`
  keeps working until all users are migrated. No silent breaking changes.
- Environments: `dev` (local, DEBUG on), `test` (CI), `prod`. One settings file each,
  all secrets from environment variables (see SECURITY.md section 10).
- Migrations: one migration per model change, committed with the code that needs it.
  Never edit a merged migration; add a new one. Data migrations get a reversible
  `RunPython` with a real reverse function or an explicit note why it is one-way.
- Zero-downtime rule: deploys must run against the previous code version, so schema
  changes are expand-then-contract (add column, backfill, switch reads, drop later).

## 8. Background jobs and print

- Task queue: Celery + Redis (or Dramatiq; decide at repo bootstrap, record the choice
  in this file). Used for: appointment reminders, report generation, export files,
  stock alert evaluation, notification delivery. Never run these in the request cycle.
- Every job is idempotent (safe to run twice) and has a retry policy with a dead end:
  after N failures it surfaces as an alert, not silent loss.
- Print: A4/A5 documents are server-rendered PDF (WeasyPrint from Django templates),
  because layout must be exact and Arabic shaping must be correct. Thermal payment
  receipts are generated client-side from a receipt endpoint's data and printed via
  the browser to the receipt printer; the receipt format is defined once in
  `frontend/src/lib/print.ts` and matches the spec's receipt content.
  Built so far: the thermal receipt only. No PDF library is installed and
  `backend/templates/` does not exist, so nothing renders an A4/A5 document yet.

## 9. First hour in the codebase

1. Read `README.md` (pack root) and skim this file's module map.
2. Read `docs/SECURITY.md` sections 1-4 before touching any endpoint.
3. Backend work: open `apps/<module>/` -> `api/` for the endpoint, `services/` for
   the write, `selectors.py` for the read. That is the whole pattern; every module
   looks the same.
4. Frontend work: open `src/features/<module>/` -> `pages/` for the screen,
   `api.ts` for the calls, `components/` for the parts. Shared look comes from
   `src/design-system/` only.
5. Before merging anything: run the checklist in `docs/CODE_REVIEW.md`.


## 10. Decisions recorded while building the foundation slice

- **Styling:** the approved prototype's CSS (`tokens.css`, `base.css`, `components.css`, `shell.css`,
  `login.css`) is ported unchanged as global files under `frontend/src/styles/`, plus a small
  `app.css` for pieces the prototype did not need as real components. Fonts, logo and login ad are
  copied unchanged. No CSS Modules or utility layer yet.
- **i18n:** a single typed Arabic dictionary (`src/i18n/ar.ts`) behind `t()`. English plugs in later.
- **Web auth:** Django session cookie plus CSRF token, same-origin through the Vite proxy (dev) or
  nginx (compose). **Mobile auth:** JWT access and refresh tokens at `/api/v1/auth/token/` (SECURITY s2).
- **Login deviations from the prototype:** no "remember this device" checkbox (SECURITY s2), no branch
  picker on the login form (the user's branches come from the server and the top-bar switcher chooses
  among them), no "last login" line (not tracked yet).
- **Background jobs:** Celery is deferred; nothing in this slice needs it.
- **Branch switcher state:** the selected branch is UI-only (sessionStorage). It is never trusted by the
  API; every query is scoped server-side from the user's grants.
- **Centre model:** one `Center` per deployment. Resale means a separate deployment per centre, so
  `create_branch` requires exactly one centre and refuses otherwise, and an owner's "all branches"
  scope is all branches of that one centre. A multi-centre deployment would need centre-scoped
  `allowed_branch_ids` first.
- **Inactive branches:** history stays reachable. An inactive branch remains in `allowed_branch_ids`
  and in `/auth/me/` (flagged `is_active: false`) so its records and audit rows can be read, and the
  switcher hides it. Services that create new records must refuse an inactive branch (rule for the
  first feature module). Deactivating needs a reason, stored in the audit row.
- **Login refusals:** unknown, inactive, wrong-password and locked accounts all return the same 401
  `invalid_credentials`; the audit log keeps the real reason. The lock check, password check, counter
  and success audit run in one transaction under a row lock.
- **Throttling:** DRF throttles use the Django cache, which is the database cache by default so every gunicorn worker and container shares it (a Redis
  cache can replace it later). The client IP is read from the right of `X-Forwarded-For` using
  `NUM_PROXIES`, which is 1 in compose (nginx is the only trusted hop; it appends the real peer
  address, so entries a client forges on the left are ignored). It becomes 2 only if a TLS
  terminator or load balancer is added in front of nginx; a value above the real hop count would
  let the client choose its address. The derived address is validated with `ipaddress` before it
  reaches the audit log or a throttle key; a malformed one falls back to the socket peer, then
  `None`. The per-IP failure budget is a database row per address with a fixed one-hour window and
  atomic increments (`LoginFailureWindow`), not a cache entry, because `DatabaseCache` has no
  atomic increment. nginx passes the terminator's `X-Forwarded-Proto`.
- **Inactive branches and the Center:** new records in a deactivated branch are refused in the
  model layer (`BranchScopedModel.save` and its manager's `bulk_create`), and a guard test fails if a
  branch-scoped model drops that. Existing rows stay editable. A partial unique constraint allows at
  most one live Center; a soft-deleted Center does not block bootstrap or branch creation.
- **Mobile tokens:** access token 10 minutes; refresh rotates and blacklists the old one; a session
  ends 30 days after the password login however often it is refreshed (`session_start` claim);
  refresh is refused for a deactivated or locked user; `POST /auth/token/logout/` blacklists the
  refresh token. Issuing a token and its audit row commit in one transaction.
- **Patients (wave 1, slice 1):** `apps/patients`. A patient belongs to the branch that created
  the file and is visible to that branch and to the owner (`BranchScopedModel`, so inactive and
  soft-deleted branches refuse new files). The file number is `<BRANCH>-<6 digits>`, taken from a
  per-branch counter row locked for the duration of the create transaction (never `max(id)+1`),
  unique in the database, never handed to two patients, and immutable (a create that rolls back
  also rolls back its counter bump, so that number goes to the next patient: numbers are gap-free
  among live files, not a promise that a number was never drawn) (a `pre_save` receiver refuses a change,
  because `BranchScopedModel` subclasses may not override `save`). Phones are stored as typed
  (`phone_raw`) and as canonical `+20...` (`phone`); names also get a normalised search form.
  Search is one query over the user's branches (trigram indexes on name and phone, exact match on
  file number and national ID), paginated. Duplicates: the same national ID is always a 409 and
  cannot be overridden (a partial unique index backs it); the same phone is a 409 listing the
  matching files, and can be overridden for a family member (`family_of`) or a shared number
  (`shared_phone_confirmed`), as the spec's "same patient or family member" choice requires.
  Matches in branches the caller cannot see come back as a branch code only. A search by exact
  file number, national ID or full phone adds `other_branches` (branch codes, no names) so the
  receptionist learns the patient exists elsewhere; a name search never does.
  National ID: 14 digits, century digit, real date, known governorate code, and it must agree
  with the birth date and gender given. The check digit is not verified (algorithm not public).
- **Patients, who sees what:** identity fields need `patients.read`. The full national ID and the
  admin `notes` need `patients.write` (read-only roles get the ID masked to its last 4 digits).
  The medical block (allergies, chronic conditions, medication, pregnancy, smoker, medical notes)
  needs `patients.medical` (owner, branch manager, doctor; spec 03-roles keeps it from the
  accountant), for reading and for writing. Everyone else gets only `has_medical_alerts`, a boolean.
  The insurance auditor's "what the approval requires" view is not built.
- **Patient creation is serialised** (branch rows locked in id order inside the create transaction)
  so the same phone submitted twice at once creates one file. Phones are not unique in the database
  because family sharing is a feature, so the guard is not airtight: an update that changes a phone
  checks duplicates but does not take that lock, and any future write path that bypasses
  `create_patient` is unguarded. The duplicate list shows at most 20 matches.
- **Open item, patients:** the rule for a branch or the owner sharing a patient file with another
  branch is not decided. Today a patient found elsewhere is a hint only.
- **Appointments (slice 2):** `apps/appointments`. The statuses are the spec's eight (booked,
  confirmed, arrived, in progress, done, no-show, cancelled, postponed). The waitlist is its own
  table, one list per branch per day, ordered by entry time only; its counter is the number
  waiting. "Late" is never stored: the UI derives it from the clock for booked or confirmed visits
  whose time has passed.
  No double booking is a database rule, not a check in code: each active appointment owns one
  `AppointmentSlot` row per 15 minutes, and `(doctor, slot_start)` is unique. A parallel booking of
  the same time loses on the constraint and returns 409 `slot_taken`. This was chosen over an
  exclusion constraint because it needs no Postgres extension. Cancelled, no-show and postponed
  visits give their slots back. A time outside the doctor's hours, inside the break, or on a day
  off is a 409 `outside_working_hours` (not a 400; the request is well formed). A bad grid or
  duration is a 400.
  Postponing needs the new date and time and books the replacement in the same transaction; a
  status change to postponed on its own is refused. Starting and finishing a visit
  (`appointments.complete`) belongs to the clinical team; reception moves the rest. Reception is
  scoped to its branch, a doctor sees only their own schedule and gets the waitlist as a count.
- **Appointments, one live visit per patient visit:** postponing stores `postponed_to` (the
  replacement) on the old row. Moving a postponed visit back to booked is refused with
  `replacement_is_live` (409) unless the replacement was cancelled or marked no-show, so a patient
  never holds two live appointments. Rows with no pointer (seed data) can still be reopened.
  Creating a booking, by hand or by promotion, closes the same patient's waiting entry for the same
  branch and local day in the same transaction (audited). Another day or branch is untouched.
- **Not built, appointments:** cancel and postpone notify nobody; there is no notification plumbing
  and it belongs with the WhatsApp slice. Open spec question: should the doctor's board list the
  waiting patients rather than only a count? Today it is a count.
- **Open item, appointments:** doctor hours and exceptions have models, seed data and enforcement
  but no editing screen or API yet. The WhatsApp offer to the waitlist is not built, so the panel
  promotes by hand. New permissions need `seed_core` on deploy.
- **Open item for the first business model:** `QuerySet.update()` and `bulk_update()` bypass
  `save`, so they can move existing rows into an inactive branch. Services must not do that; add a
  guard (or a queryset method) when the first branch-scoped model lands.
- **Open items (not done here):** a Content-Security-Policy and HSTS on the nginx static responses
  (HSTS is set by Django for API responses only); the database-level append-only grant on the audit
  table (INSERT/SELECT only for the app role, a deploy-time step); MFA; password reset; a Redis cache
  if the DB cache becomes a bottleneck; Dependabot and a weekly `pip-audit`/`npm audit` run are in
  `.github/`.
- **Not built:** MFA, password reset, mypy, any feature screen.

### 10.x Money slice (apps/billing)

Rules live in `docs/MONEY-RULES.md` (22 numbered rules; test names carry the numbers).

- Money is integer piasters in the database and EGP strings in the API. The server computes every total; the invoice screen shows a preview only.
- Two doctor grades (specialist, consultant) are data rows. Prices are per procedure, branch and grade, effective-dated, and never edited (a change is a new row).
- Five payment methods: cash, card, Vodafone Cash, InstaPay, Orange Cash. Non-cash needs a reference.
- Discounts: owner and branch manager; above the setting (default 10% of the invoice) only the owner. Audited with before and after.
- Installments are promises with due dates, not payments. The earliest unpaid part is the follow-up date.
- Shifts: one open shift per user per branch. Close is refused while the shift has draft invoices (409 `shift_has_drafts`) and locks the shift. Lock order is shifts by id, then the invoice, then (at issue only) the number counter, in every service (`common.lock_invoice_in_order`). The invoice lock is not redundant with the shift locks: a payment locks its cashier's shift and the invoice's shift, so two payments from different shifts share only the invoice row. A regression test runs issue, void, payment and refund against each other.
- A payment on an invoice whose shift is closed goes to the collector's current open shift, flagged `late_collection`. A refund is a new negative row in the refunder's open shift (accountant or owner). A void is possible only while the invoice's shift is open and net paid is 0; after close the correction is a refund. Rows are never deleted.
- The patient balance is derived only (invoiced minus paid), read-only, shown on the invoice and the patient header; a failed request shows a dash.
- Invoice numbers are assigned at issue; a draft has none and is deleted, not voided (unbroken series for e-invoicing).
- Receipt: 80 mm, black and white safe, real Code 128 barcode as SVG, print CSS with `@page` 80mm.

Not built, by decision: completed-procedure pricing, deposits and auto-deduction, the company/patient split, copay, claims and company statements (company price lists exist: MONEY-RULES 23-26), ETA e-invoicing, tax numbers, credit notes, and a deposit-aware patient account.
