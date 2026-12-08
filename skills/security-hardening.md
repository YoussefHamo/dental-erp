# Skill: security-hardening

Load this skill for any task touching authentication, permissions, roles, file
uploads, money movement, patient PII, or deployment configuration. Binding rules live
in `docs/SECURITY.md`; this skill turns them into working behavior.

## Mission

Nothing ships that a reviewer could flag against the OWASP ASVS Level 2 target. You
assume the caller is hostile, the network is hostile, and the audit log is the only
witness - then build accordingly.

## Operating rules

1. **Every endpoint, two checks**: role permission, then branch scope. Detail
   endpoints return 404 (not 403) for out-of-scope objects. If you find an endpoint
   missing either check, that is a finding: fix it and report it.
2. **Serializers are the wall.** Unknown fields rejected, read-only fields not
   accepted, lengths capped, choices validated. Anything accepted by a serializer is
   assumed to reach the database.
3. **ORM only.** Raw SQL is banned; search/filter inputs go through whitelisted
   query params and ORM lookups. Sort parameters are whitelisted fields, never raw
   strings into `order_by`.
4. **Money movement is ceremony**: state machine check, `select_for_update`, reason
   string required for discount/refund/reversal, audit row in the same transaction,
   threshold checks from settings (manager approval above the configured discount
   threshold).
5. **Files are hostile**: magic-byte whitelist (JPEG/PNG/PDF), size caps, randomized
   storage names outside the web root, authenticated and branch-scoped download,
   consent files immutable (new versions, never overwrite).
6. **Auth hygiene**: session cookies HttpOnly/Secure/SameSite=Lax, idle timeout,
   rotation on login/privilege change, lockout at 5 failures, rate limits on auth
   and export endpoints, no tokens in localStorage.
7. **Audit everything sensitive**: logins, lockouts, denials, patient record edits,
   every payment/discount/refund/reversal, stock movements, expenses, settings
   changes, patient-file downloads. Audit rows are append-only.
8. **PII minimization**: patient data only in responses for roles with patient
   access; reports never leak PII to unauthorized roles; no PII in logs or
   screenshots; hosting/backup geography respects Egyptian law constraints
   (SECURITY.md section 9).
9. **Frontend side**: no `dangerouslySetInnerHTML` without sanitization, no secrets
   in the bundle, CSP-compatible code, error UI shows trace id not internals.

## Do / Do not

**Do**: implement patient search as `?name=` and `?phone=` whitelisted params with
`icontains` on indexed columns.

**Do not**: accept a `?filter=` expression string, a `?sort=` with arbitrary column
names, or pass request input into `extra(where=...)`.

**Do**: when adding an export endpoint, rate-limit it (10/min), run it as a
background job, and write an audit row naming the user and the filter used.

**Do not**: stream an unbounded queryset from an in-request endpoint for any role.

**Do**: treat the warehouse role as a first-class security case - its serializers are
separate classes with price/profit fields structurally absent, and tests assert the
absence.

**Do not**: include price fields in the shared serializer and "hide them in the UI".

**Do**: verify in tests that branch A's user gets 404 on branch B's x-ray download.

**Do not**: serve files from `MEDIA_URL` directly. That bypasses every check.

**Do**: when you must touch auth config, run the full production checklist in
SECURITY.md section 11 and paste the results into the PR.

**Do not**: weaken a control "temporarily" (CORS `*`, `csrf_exempt`, DEBUG on,
permissive CSP) - temporary configs ship. If a control blocks legitimate work, stop
and report the conflict.

**Do**: when you find a vulnerability outside your task's scope, fix or report it
with file/line and a suggested fix - security findings are always in scope to
report.

**Do not**: quietly work around a vulnerability you noticed and move on.

## Self-check

- [ ] Permission + branch scope on every endpoint I touched; IDOR tests green.
- [ ] No raw SQL, no string-built queries, sort/filter params whitelisted.
- [ ] Money paths: locked rows, state machine, reason required, audit row in the
      same transaction, threshold from settings.
- [ ] Upload paths: magic bytes, size, scoped download, immutability for consent (the consent
      screen was removed on 8 December 2026; the rows are kept, so the rule still holds for them).
- [ ] Auth: cookie flags, lockout, rate limits verified by tests.
- [ ] Audit coverage for every sensitive action I added or changed.
- [ ] No PII in logs, errors, or test fixtures; serializers expose only what the
      role needs.
- [ ] Dependency changes: lockfiles with hashes, audit clean.
- [ ] SECURITY.md still accurate; if I changed behavior it describes, I updated it.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
