# Security

Target: **OWASP ASVS Level 2**. This app stores medical records and moves money; Level 2
is the floor, not a goal. Every item below is binding for every merge that touches the
affected area. This document is about THIS app, mapped to its modules, not a generic
checklist.

## 1. OWASP Top 10 (2021) mapped to this app

| Risk | Where it bites in this app | Control |
| --- | --- | --- |
| A01 Broken access control | Receptionist reading another branch's patients; warehouse role seeing prices; doctor editing billing | Server-side permission check on every endpoint (section 4); branch scoping on every queryset; IDOR tests on every detail endpoint (TESTING.md) |
| A02 Cryptographic failures | Patient PII at rest, passwords, sessions | TLS everywhere; Argon2id password hashing; encrypted backups; secrets in env only |
| A03 Injection | Search fields (patient name, phone), report filters | ORM only, no raw SQL (section 5); parameterized everything; output escaping is React's default and must not be disabled |
| A04 Insecure design | Discounts/refunds without audit; stock issued without a record | Audit log on sensitive actions (section 9); money and stock moves only through service functions with invariants |
| A05 Security misconfiguration | Django DEBUG, headers, CORS | `prod.py` checklist (section 11); security headers middleware; strict CORS allow-list |
| A06 Vulnerable components | pip/npm dependencies | pip-audit + npm audit in CI, Dependabot/Renovate on (section 12) |
| A07 Auth failures | Staff logins on shared reception PCs | Lockout + rate limiting (section 3); session rules (section 2); no shared accounts |
| A08 Data integrity failures | Restore from backup, CI artifacts | Backup restore tests (section 13); pinned dependencies with hashes |
| A09 Logging failures | "Who changed this invoice?" unanswered | Structured audit log (section 9); security event logging (logins, lockouts, permission denials) |
| A10 SSRF | No outbound URL fetching from user input exists in the spec; if one is added (e.g. insurance API), allow-list hosts and block internal ranges | Network egress allow-list in prod |

## 2. Authentication and sessions

- Auth method: Django session auth with HttpOnly, Secure, SameSite=Lax cookies. The
  React SPA is same-site with the API, so no bearer tokens in `localStorage` (a
  `localStorage` token is an XSS loss of the account). If a mobile app or third-party
  API client appears later, add short-lived JWT access tokens for that surface only;
  record the decision in ARCHITECTURE.md.
- Passwords: Argon2id (`django.contrib.auth` hasher). Minimum 10 characters for
  staff; no composition rules beyond that; check against a breached-password list.
- Session: 12-hour idle timeout, absolute 7-day expiry, rotate session id on login
  and on privilege change. Logout invalidates server-side.
- A password change ends the sessions the old password opened. A browser session does this
  through Django's own session hash; a mobile refresh token carries `password_changed_at`
  (`pwd_at`) and is refused once the password is newer than the token
  (`core/services/tokens.py`). An access token already issued lives at most 10 minutes.
- No "remember me" on shared reception PCs: the login page offers no persistent-login
  checkbox. Record this as a deliberate product-security choice; if the owner wants
  one, it is a spec change, not a code change.
- MFA: out of scope for phase 1 unless the spec adds it. The user model keeps the
  field slot free so it can be added without migration pain.

### 2a. Username sign-in and first owner bootstrap (6 Dec 2026)

Usernames accept Arabic and internal spaces. Only surrounding whitespace is trimmed; stored case
and script are preserved. Employee ids and work emails remain accepted for existing staff.
Existing usernames are backfilled from employee ids. A cross-identifier match to two different
accounts is refused rather than silently choosing one. Staff creation rejects such collisions.

The deployment-only `seed_owner` command reads `OWNER_PASSWORD` from the environment and validates
normally. The owner explicitly chose a numeric password for his own initial account (Telegram
66801507, confirmed 66804680). Its `--allow-owner-password-exception` flag applies only to that
single-owner bootstrap, records an audit marker and does not change reset or password-change
validation. Never put the password in source code or command-line arguments. The owner can sign
in with that initial password, but a later numeric replacement is refused by normal validators.

## 3. Rate limiting and lockout

- Login: 5 failed attempts per account -> 15-minute lock; 20 failed attempts per IP
  per hour -> throttle. Lockout events logged and surfaced to admin.
- API-wide: per-user rate limit (default 100 req/min, tuned per endpoint class);
  auth and export endpoints stricter (10/min).
- Implementation: `django-ratelimit` or DRF throttling backed by Redis; the limiter
  key is user id + IP. No endpoint may opt out without a comment citing this file.

## 4. Authorization: RBAC + branch scoping

- Roles come from the spec's permission matrix (Notion). Code defines the role set in
  `core/permissions.py`; adding or renaming a role is a spec-referenced change.
- Two checks on **every** endpoint, in this order:
  1. **Role check** - does this role have this action on this module?
     Example: the warehouse role can create stock movements and read quantities, and
     can never read selling prices or profit figures; price fields are excluded from
     serializers for that role, not merely hidden in the UI.
  2. **Branch check** - is the target record inside the user's allowed branches?
     Implemented in one place: `core.permissions.BranchScopedPermission` plus a
     `for_user(queryset, user)` selector helper. No view writes its own ad-hoc branch
     filter.
  3. **Money-edit check, on writes that change an amount** - a person who may read money is not
     automatically a person who may change it: `money.edit` (owner, branch manager, company
     reviewer) is asked in the service that writes, and a refusal is 403 `money_edit_forbidden`
     (MONEY-RULES 21). The screen hides the field; the service is the boundary, so a grant for a
     neighbouring power (a discount, an approval answer) never carries it.
  4. **Shift check, on money lists only** - a cashier's list answers for the drawers they
     stood behind (`money.own_shift`, MONEY-RULES 38). It lives in `billing.selectors`
     beside `for_user`, never in a view, and it narrows lists only: one record still
     answers by branch, so an old debt stays collectable and a receipt still prints.
- Object-level checks on detail endpoints: fetching `/api/v1/patients/123/` for a
  patient in another branch returns **404**, not 403 (do not leak existence).
- Every endpoint test suite includes an IDOR test: user from branch A requests a
  branch B object and gets 404.
- Frontend hides what the user cannot do, but this is UX only; the API is the
  boundary.

### 4a. The settings codenames, and who holds them

Three codenames share one screen and are not the same power. They are easy to conflate, and
conflating them is how a branch manager ends up either locked out of their own staff list or
holding the owner's role editor.

| Codename | What it allows | Owner | Branch manager | HR |
|---|---|---|---|---|
| `staff.manage` | Add a person, set their branch and grade, reset a password. Read and write `/api/v1/staff/`, read `/api/v1/staff/role-options/` | yes | yes | yes |
| `schedule.manage` | Branch hours, clinic count, booking durations, a doctor's week and dated exceptions (`/api/v1/settings/...`) | yes | yes | no |
| `roles.manage` | The roles themselves (`/api/v1/roles/`), the permission catalogue (`/api/v1/permissions/`), and anyone's own overrides (`/api/v1/staff/<id>/permissions/`) | yes | no | no |

Rules that follow from the split:

- A role is scoped by branch. `staff.manage` reads and writes only the people in the caller's own
  branches; another branch's person is a **404** on read and on write. `roles.manage` is a
  whole-centre power and reads everyone.
- Changing an **existing** person's role is `roles.manage`, not `staff.manage`: a role is a set of
  powers, and `staff.manage` gives someone a branch and a grade. Adding a person still needs a
  role chosen, and the picker (`/staff/role-options/`) returns names only, never the permission
  sets, and never the owner role.
- `staff.manage` cannot place anyone outside the caller's branches (404, the same answer as a
  branch they cannot see).

### 4b. A temporary password

`User.must_change_password` is set by every reset and every new person. It is enforced by
`core.middleware.MustChangePasswordMiddleware`, not by the browser: while it is set, every endpoint
answers `403 must_change_password` except `/api/v1/auth/me/`, `/api/v1/auth/password/`,
`/api/v1/auth/logout/`, `/api/v1/auth/token/logout/` and `/api/v1/auth/csrf/`. Both the session
cookie and a bearer token are checked. Each refusal writes a `permission_denied` audit row.

### 4c. Times

Storage is UTC. Display, and the hours a person types, are Africa/Cairo wall-clock, which is UTC+2
in winter and UTC+3 while Egypt's summer time is in force, so the offset is never written down in
the code or on a screen: the zone does the arithmetic.
Every comparison between an appointment and a branch's or a doctor's hours converts the stored
instant into Cairo first; comparing the UTC clock against a 10:00 opening reads a 10:00 visit as
08:00 and refuses a save that is legal at the clinic. The screen says only that the times it shows
are Cairo's, because that is what a branch manager needs to know.

## 5. Input validation and data access

- Serializers are the validation boundary: every write endpoint has an input
  serializer; unknown fields are rejected (`to_internal_value` override), not ignored.
- All data access through the ORM. **Raw SQL is banned**: no `RawSQL`, no
  `extra()`, no cursor calls. If a report genuinely needs a window function or a
  complex aggregate, write it with ORM expressions (`Window`, `F`, `Subquery`);
  if that is truly impossible, the exception needs a written justification in the
  PR and a review from two people, and the query must be fully parameterized.
- File paths, print templates, and any server-side rendering treat all patient and
  staff fields as untrusted text.
- React: no `dangerouslySetInnerHTML` anywhere without a sanitization wrapper and a
  comment citing this section.

## 6. File upload safety (x-rays, prescriptions, consent forms)

- Allowed types: JPEG, PNG, PDF and uncompressed DICOM. Whitelist by magic bytes (DICOM is the
  `DICM` marker at byte 128), never by extension or `Content-Type` header alone.
- Limits: 15 MB per file, 60 MB for a DICOM; 500 MB total per patient, enforced in the service
  layer. All are constants in `apps/patients/services/clinical.py`.
- Storage: files land outside the web root under randomized names; served through an
  authenticated download endpoint that checks role + branch scope. Never expose a
  direct static/media URL pattern for patient files.
- PDFs are rendered, never executed; no server-side processing that follows embedded
  links or JavaScript. The one exception to "uploads are not processed" is DICOM preview
  rendering (`services/dicom.py`): it decodes at upload, inside the upload transaction, with
  the pixel count (`MAX_DICOM_SAMPLES`) checked from the header before anything is decoded.
  Compressed transfer syntaxes are refused (no codec is installed). Only a short whitelist of
  tags (modality, study date, body part, device, frame count) is ever copied out; the DICOM
  patient name, ID and birth date never reach a row, a log line or an error message, and
  nothing derived from pixel data is logged. A parse failure logs the exception type only.
  A file that cannot be rendered leaves no row and no stored file.
- The original DICOM is kept untouched and downloaded through its own authenticated,
  branch-scoped endpoint as an attachment; the tab shows the rendered PNG preview.
- Filenames are stored as metadata for display only and are sanitized on display.
- Signed consent files (per procedure, per the spec) are immutable once attached. The consent
  screen was removed on 8 December 2026; the rule stays for the rows already attached, and the
  endpoint that serves them is still open for that history:
  replacement creates a new version row; the old file is never deleted (audit).

## 7. Money, discounts, refunds (A04 in practice)

- All money movement (payment, discount, refund, reversal) goes through billing
  service functions that:
  - run in `transaction.atomic()`,
  - verify the invoice state transition is legal (state machine in the service),
  - require a reason string for discount/refund/reversal,
  - write an audit row (section 9) before committing.
- Discounts above a per-center threshold (a `settings_app` value, per the spec's
  rule that such things are adjustable) require a manager role; the threshold is
  configuration, not code.
- No endpoint ever deletes a payment or invoice; reversal creates an offsetting row.

## 8. Audit logging

- `core.AuditLog`: `actor`, `role_at_time`, `branch`, `action`, `object_type`,
  `object_id`, `before`/`after` (JSON diff), `reason`, `ip`, `timestamp` (UTC).
- Logged actions at minimum: login success/failure, lockout, permission denied,
  create/edit/delete (soft) of patient records, every payment, discount, refund,
  reversal, stock receipt/issue/adjustment, expense, attendance correction, settings
  change, file upload/download of patient files.
- Audit rows are append-only: no update or delete path exists in the codebase, and
  the DB role used by the app has no UPDATE/DELETE grant on the audit table.
- Reports module provides the audit viewer UI (admin role only).

## 9. Medical PII and Egyptian law

- Patient identity, contact, medical history, x-rays, prescriptions, and consent
  files are sensitive personal data. Access is need-to-know by role; the reports
  module never exports PII to roles that do not have patient read access.
- Egypt's Personal Data Protection Law No. 151 of 2020 applies: personal data needs a
  lawful basis (here: patient consent and treatment), must be collected for a stated
  purpose, kept accurate, and protected; the law restricts cross-border transfer of
  personal data without regulator approval. Practical consequences for the build:
  - Host the production database and backups inside Egypt unless the owner has legal
    advice permitting otherwise. Record the hosting decision in this file once made.
  - Collect only what the spec's patient form requires; do not add fields for
    convenience.
  - Support correction of patient data through audited edit flows (the spec's edit
    flow covers this); support export of a patient's own file on request.
  - Breach handling: security events are logged centrally; a documented
    notify-the-owner runbook lives in the ops docs (to be written at deploy time).
- This section is engineering guidance, not legal advice; the owner should confirm
  compliance obligations with counsel.

## 10. Secrets and configuration

- All secrets (DB password, SECRET_KEY, any API keys) come from environment
  variables; `settings/base.py` reads env and refuses to start with a missing secret
  in prod. No secrets in git, ever; CI runs a secret-scan (gitleaks or trufflehog).
- `.env` files are gitignored; a `.env.example` with dummy values documents required
  variables.
- Django `SECRET_KEY` is rotated on any suspected leak; session invalidation on
  rotation is accepted.

## 11. Production configuration checklist

- `DEBUG=False`, `ALLOWED_HOSTS` exact, HTTPS enforced (`SECURE_SSL_REDIRECT`,
  HSTS 1 year, includeSubDomains once verified).
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: same-origin`, a CSP allowing self + the API origin only
  (tightened during the first frontend hardening pass; no `unsafe-inline` scripts).
- CORS: same-origin deployment needs no CORS; if split origins appear, allow-list the
  exact frontend origin, never `*`.
- Cookies: `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`,
  `CSRF_COOKIE_SECURE`; CSRF on all session-auth writes (DRF enforces this for
  session auth; no `csrf_exempt` anywhere).
- Error pages disclose nothing; 5xx goes to structured logs with trace ids.
- Access logs keep the method and the path and never the query string: a patient search is
  `GET /api/v1/patients/?q=<name or phone>`, so gunicorn's format is `%(m)s %(U)s` and nginx's
  log_format uses `$uri` (`backend/gunicorn.conf.py`, `frontend/nginx/default.conf`). No request
  body, password, token or patient identifier is logged anywhere.
- The access logs also leave out the Referer: the search screen keeps what was typed in the page
  URL, so every API call from that page sends it back as the Referer. They keep the client address
  (`X-Forwarded-For`) and the trace id (`X-Trace-Id`) instead. `Referrer-Policy` is unchanged,
  because Django's CSRF check on HTTPS needs the referrer.
- Residual, accepted: nginx's ERROR log prints the request line and the referrer when an upstream
  fails, and `log_format` cannot reach it. We accept that rather than lower the error level and
  lose the errors.
- Every `/api/` answer carries `Cache-Control: no-store`: a reception PC is shared, and the next
  person at that desk must not find the previous patient in the browser's cache.

## 12. Dependencies and containers

- Python: pin with hashes (`pip-compile --generate-hashes` or Poetry lock); audit with
  `pip-audit` in CI on every merge and weekly on main.
- Python runtime: 3.12 is the only supported runtime (CI and the Dockerfile). The locks are
  universal and carry a 3.10 resolution only so a 3.10 dev sandbox can install: on 3.10 Pillow
  resolves to 11.3.0, which has known advisories (fixed in 13.0.0, which needs Python 3.11+).
  That pin is dev-sandbox only. Never run the app, or build an image, on 3.10, and keep
  `pip-audit` on the 3.12 resolution.
- Node: `npm ci` from lockfile only; `npm audit` in CI; Dependabot or Renovate opens
  update PRs weekly.
- Containers (when added at deploy time): minimal base image, non-root user, no
  secrets in layers; image scanned (Trivy or Grype) in CI, and the scan failing on
  high/critical blocks release.

## 13. Backup and restore

- PostgreSQL: automated daily dump plus WAL archiving (point-in-time recovery) once
  hosting is chosen; patient files backed up with the same cadence.
- Encryption at rest for backups; backup storage is a separate account/permission
  boundary from the app.
- **Restore is tested, not assumed:** a scripted restore into a scratch database runs
  at least monthly and after any backup-config change; the result is logged.
- Retention period is an ops decision to record here once the owner confirms it
  (medical-record retention has legal dimensions - see section 9).
