# Project state

Read this before touching the code. It says what the system is, how it is built, what has landed,
what is open, and which decisions do not move. Depth lives in `docs/`; this file is the map and the
current position on it.

Written 10 December 2026, against `main` at `2057bbe`. It names a commit, so it ages: when something
lands on `main` or a decision changes, update this file on the same branch, not later.

## 1. What the system is

A full ERP for one dental centre with six branches, Arabic first and RTL throughout, built to a
product spec that the owner writes in Notion (`docs/spec/` is the mirror of it). The owner,
Youssef Mohamed, is not writing the code: AI agents write it under his decisions, and every change
goes through the review gate in section 5.

- **One centre, six branches.** Branch codes are fixed: MI ميامي, SM سموحة, NS نادي سموحة,
  WD الورديان, AG العجمي, HV هانوفيل (`docs/spec/07-decision-log.md`, 3 December).
- **Miami (MI) is the pilot branch.** The demo day, the demo clinics and the counters are built in
  its shape, and `make demo-day` defaults to it.
- **Resale later.** The schema carries a `Center` above `Branch` from day one, but one deployment is
  one centre: `create_branch` refuses a second centre, and an owner's "all branches" scope means all
  branches of that centre. No multi-tenant onboarding is built (`docs/ARCHITECTURE.md` s1, s10).
- **Patient identity is centre-wide; visits, invoices and records belong to a branch.** A patient
  registered in Miami is the same file everywhere; the branch that created it and the owner can open
  it (`docs/ARCHITECTURE.md` s10, "Patients, who sees what").
- **Delivery is waves of slices.** Wave 1 was patients; appointments, the chart, money, insurance
  and claims, reports and CRM followed, each landing as reviewed slices. Nothing lands half-reviewed.

## 2. Architecture and stack

Modular monolith: one Django project, one PostgreSQL database, one API, one React SPA. No
microservices, no second database, no server-rendered pages except print (`docs/ARCHITECTURE.md` s1).

**Backend** (`backend/`): Django + DRF, Python 3.12, Postgres 16. One app per module under
`backend/apps/`. Inside an app: `models.py`, `api/` (views + serializers), `services/` (writes),
`selectors.py` (reads), `tests/`.

| App | Owns |
| --- | --- |
| `core` | users, roles and the permission registry, branches and the centre, audit log, notifications, login and throttling, staff and role screens, the live "has anything changed" endpoint, the demo seeds |
| `patients` | patient identity and search, medical block, x-rays and documents, DICOM preview, insurance cards |
| `appointments` | booking, doctor hours, chairs and clinics, waitlist, the eight visit statuses |
| `chart` | the two odontograms, findings, treatment plans, completing a procedure, undo requests and decisions |
| `billing` | prices, invoices, payments, discounts, deposits (advances), patient credit, refunds, shifts and counters, statements, receipts |
| `insurance` | companies and payers, coverage, per-procedure approval requests, the reviewer's decisions, monthly claim batches |
| `reports` | read-only figures over the other modules; no models of its own |
| `home` | the home screen: today, what waits on you, approvals and undo queues |
| `crm` | contacts and complaints per branch |

`docs/ARCHITECTURE.md` s2 is the target module map and names modules not built yet: `lab`, `stock`,
`expenses`, `hr`, `settings_app`. Where it and the code differ on an app name (`charting` there,
`apps/chart` here), the code is what runs.

**Frontend** (`frontend/`): React + TypeScript + Vite, TanStack Query, react-router, zod at the
form boundary. `src/features/<module>/` mirrors the backend apps one to one (`api.ts`, `pages/`,
`components/`, `types.ts`); shared UI lives only in `src/design-system/`; the Arabic dictionary is
`src/i18n/ar.ts` behind `t()`; the router and its screens are in `src/App.tsx`.

**The write path is always the same**: page -> feature `api.ts` -> DRF view (authentication, then a
permission class that checks role and branch scope) -> serializer (shape only) -> one service
function inside `transaction.atomic()` -> serializer. Business rules live in `services/`, never in a
view or a serializer. Cross-module writes call the other module's service; cross-module reads go
through its `selectors.py`.

**Errors** have one shape (`docs/ARCHITECTURE.md` s6): `{"error": {"code", "message",
"field_errors", "trace_id"}}`, with a stable snake_case code the frontend switches on. 400
validation, 403 permission, 404 not found in your branch, 409 invariant conflict, 429 throttled.

**Money** is whole piasters in the database (`BigIntegerField`, suffix `_pt`) and EGP strings in the
API ("850.00"), never a float and never a JSON number. The server computes every total.

**Permissions** are codenames (`<module>.<action>`) in `apps/core/permissions_registry.py`, with a
role matrix that a test walks: eight seeded roles (owner, branch manager, doctor, reception,
accountant, warehouse, HR, insurance auditor), all editable from the permissions screen except the
owner's, and a new role starts with no branches until someone assigns them. Every endpoint checks
server-side; hiding a button is not a permission.

**No background jobs yet.** Celery and Redis are deferred by decision; nothing in the product runs
outside the request cycle today (`docs/ARCHITECTURE.md` s8, s10).

**Print**: one receipt exists, the 80 mm thermal payment receipt, rendered client-side from a
receipt endpoint and printed through the browser (`frontend/src/lib/print.ts`). A4/A5 documents as
server-rendered PDF (WeasyPrint from Django templates) are the target in `docs/ARCHITECTURE.md` s8
and are **not built**: no PDF library is in `backend/requirements/`, there is no `backend/templates/`,
and no service renders one.

## 3. Run it locally

Docker only, nothing leaves the machine (the app listens on `127.0.0.1`):

```
docker compose -f docker-compose.setup.yml run --rm setup      # creates .env with generated secrets
make demo                                                     # build, start, seed synthetic data
```

`make demo-day` adds one branch's full day (600 patients by default, 115 issued bills, one patient
left owing on purpose so the close refusal is clickable). `make up` starts the stack with the centre,
branches and roles only, and no demo patients. `make down` stops it, and `docker compose down -v`
starts again from nothing. The password for every demo account is `DEMO_USER_PASSWORD` in `.env`;
the employee ids are in `README.md`.

Native: `make setup`, point `DATABASE_URL` at a Postgres, then `manage.py migrate` and `manage.py
seed_core`, `runserver`, and `npm run dev` in `frontend/`.

**All of this data is synthetic** (source marked `DEMO`). Nothing here is a real patient, and
nothing real goes in until the owner says the system is complete (section 11).

## 4. Tests, lint, CI

- `make test` runs pytest (backend) and vitest (frontend). `make lint` runs ruff check and format,
  eslint and `tsc --noEmit`. `make audit` runs pip-audit and npm audit.
- Backend tests are pytest with `factory_boy` fixtures, one test file per service or selector plus
  `test_api_<resource>.py` per resource. Every money, permission and branch-scope rule has a test.
  Most money rules carry their number in the test's name (`test_rule23_...`, `test_39_...`), which
  is true of rules 1-26 and 37-39; the chart and approval rules 27-36 and rule 40 are tested under
  descriptive names instead.
- Frontend tests are vitest + Testing Library against MSW, one file per screen or unit, no snapshots.
- CI (`.github/workflows/ci.yml`) runs on **every push and pull request**, not only on `main`, in
  five jobs: `backend` (ruff check, ruff format, pytest, pip-audit), `frontend` (lint, typecheck,
  test, build, npm audit), `secrets` (gitleaks over the full history), `compose` (a clean `make demo`,
  health through the proxy, the demo seed run twice, a real login, forwarded-scheme checks), and
  `gates` (below). A weekly workflow re-runs both dependency audits on `main`.
- `docs/TESTING.md` is the definition of done per phase: services, API, money flows, security tests
  (IDOR on every detail endpoint, the role matrix, uploads, CSRF), and no skipped tests.

## 5. How a change lands

1. One branch per change, one logical commit per change, on top of current `main`.
2. The author runs the tests and reads the output. A green run is a fact about the run, not a review.
3. A **reviewer who is not the author** reads the diff and signs it: `docs/reviews/<sha>.md`, the
   filled form from `docs/CODE_REVIEW.md`, with the reviewer's own name or agent id. The reviewer's
   identity must not be, or contain, any part of the author's (name, address, initials), and the
   commit that adds the form must not be authored by the author's address.
4. `scripts/ci/review_form.py --head <sha>` refuses a head with no form behind it; the `gates` job
   runs it on every push, after `scripts/ci/selftest.py` (the gates' own tests) and
   `scripts/ci/no_skip_gate.py` (no `skip`, `only` or `xfail` added without a reason on the same
   line).
5. Only then does the branch land on `main`, as a merge commit whose message names the branch, the
   signed commit and the form (for example "Merge feat/advance-refund (dd76683, signed 8172c63) into
   main"). The branch's own commits are never rewritten on the way in. **A signed commit is never
   rewritten at all**: no amend, no rebase, no force-push of it. The sha the reviewer signed is the
   sha that lands.
6. Nothing lands on anyone's word alone: the reviewer signs and the owner decides.

## 6. Deploy

Two images from this repo, no others: `api` (gunicorn, `backend/Dockerfile`) and `web` (nginx,
`frontend/Dockerfile`), plus a Postgres service. **`web` is the only public entry point**: it serves
the SPA and proxies `/api/` to the API over the private network, so session and CSRF cookies stay
same-site. nginx appends the real peer address to `X-Forwarded-For` and passes the terminator's
scheme through.

The API container command is `migrate`, then `createcachetable`, then gunicorn, so a deploy applies
its own migrations. That is safe with one replica only; with more than one, both steps move to a
pre-deploy command. Nothing seeds on start: `seed_core` and the demo seeds are explicit commands.

Production settings need, from the environment and nothing else: `DJANGO_SECRET_KEY` (the app
refuses a short or placeholder key), `DATABASE_URL`, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, `TLS_ENABLED=1`, `NUM_PROXIES` (1 behind nginx alone, 2 when a TLS
terminator or load balancer sits in front of nginx; too high lets a client choose its own address),
and `GUNICORN_WORKERS` for a small instance. Health is `GET /api/v1/health/`.

The current host is Railway (two services plus Postgres, one region, free plan). The step-by-step
runbook is not on `main` yet; it lives on the `deploy/railway-free` branch, and the platform console
is the source of truth for what is actually running.

**Deploying is the owner's step, never an agent's.** No agent deploys, and no agent touches a live
service or the production database. A read-only database role exists for inspection; its
credentials are handed out separately and are never in this repo.

## 7. Money rules in brief

`docs/MONEY-RULES.md` is binding and has 40 numbered rules, each with a test behind it. The number
is in the test's name for rules 1-26 and 37-39; rules 27-36 (the chart and the approvals) and rule 40
are tested under descriptive names. Read the file before changing anything that touches money. The
shape of it:

- Whole piasters in the database, EGP strings in the API, every total computed on the server
  (rules 1-3).
- A price is frozen on the line when the line is added, and prices are never edited: a change is a
  new row with a new date (rule 4).
- `draft -> issued -> void`. A draft has no number and is deleted, not voided; an issued invoice is
  never edited; after the shift closes a correction is a refund, never an edit (rules 8-9).
- Five payment methods (cash, card, Vodafone Cash, InstaPay, Orange Cash), non-cash needs a
  reference, and every payment and refund is recorded in the collector's open shift (rules 10-12).
- A refund is two people and two steps: the desk asks, the accountant or owner decides, and the
  person who asked is never the person who approves or executes (rule 14).
- A discount needs the money role, a reason and an audit row; above the limit (default 10% of the
  gross) only the owner (rules 6-7).
- One open shift per user per branch; a close is refused while that shift holds drafts, and the
  branch manager reviews a closed shift without changing its numbers (rules 16-18).
- The chart is where money starts: completing a procedure freezes its price and split and bills it;
  undoing a completion writes an opposite line on the same invoice, never a deletion (rules 27-30,
  37).
- A deposit is money the patient leaves before there is an invoice. The next invoice takes the
  deposits first, oldest first, then any credit the patient carries; what is left can be asked back
  as a refund (rules 31, 37, as the owner decided on 9 December).
- A company's procedure is approved before it is done, per procedure (موافقة, not a claim). The
  reviewer answers with an amount, the patient share is the total minus that amount, a rejection or
  a shortfall moves to the patient, and the company's total equals the sum of the lines to the
  piaster (rules 34-36).
- Every money mutation writes an audit row in the same transaction, and every money record says who
  made it, when, and who touched it last (rules 20, 40).

## 8. Decisions that must not be reopened

Each line is recorded in this repo, or was decided by the owner directly and is recorded here for the
first time; the right-hand column says which. Do not re-litigate one because it looks odd; if one
blocks the work, raise it, do not route around it.

| Decision | Where it is recorded |
| --- | --- |
| Django + DRF, React + TypeScript, PostgreSQL, modular monolith, API-first | `docs/spec/07-decision-log.md` (2 Dec), `docs/ARCHITECTURE.md` s1 |
| One centre with six branches, resale possible later, one `Center` per deployment, no multi-tenancy | `docs/spec/01-overview.md`, `docs/ARCHITECTURE.md` s1, s10 |
| Branch codes MI, SM, NS, WD, AG, HV | `docs/spec/07-decision-log.md` (3 Dec) |
| Arabic first, full RTL, English optional and never a reason to break RTL | `CLAUDE.md` 5, `docs/UI_UX.md` s5 |
| Money in whole piasters, EGP strings over the API, the server computes every total | `docs/MONEY-RULES.md` rules 1-3 |
| Prices are effective-dated rows, never edited; the price and the split freeze at completion | rules 4, 28 |
| Five payment methods, no installment company, non-cash needs a reference | rule 10 |
| Deposits are applied to the next invoice (oldest first), then patient credit; what is left is refundable | rules 31, 37, owner's decision 9 December |
| Per-procedure موافقة, not a claim; the claim is a report; the payer answers line by line; rejection and shortfall move to the patient and the clinic absorbs no difference | rules 34-36, `docs/spec/07-decision-log.md` (7-8 Dec) |
| The company reviewer is an employee with reception's rights plus the answer, and there is deliberately no second guard between the request and the answer | `docs/spec/03-roles.md`, decision log 7 Dec |
| A completed procedure comes back by an opposite line, never a deletion; the person who asks for an undo never approves it | rule 37, decision log 5 Dec |
| A refund is the accountant's or owner's, recorded with amount, reason, date and who did it | decision log 3 Dec, rule 14 |
| No patient-facing screen: the patient hears amounts and approvals verbally and sees nothing in the system | decision log 7-8 Dec, `docs/claims-gap-list.md` item 8 |
| No printed approval document: the request goes to the reviewer's screen, and the only paper is the approval or transfer letter uploaded to patient documents | `docs/claims-gap-list.md`, correction under it |
| The signed consent screen was removed (8 December); the rows already attached stay and stay immutable | `docs/SECURITY.md` s6 |
| Appearance and layout work is postponed until the owner has tried the app; a functional fix that needs a layout change says why before it is made | the owner, 9 December 2026; recorded here |
| No real patient data until the owner says the system is complete | the owner; recorded here |
| Decisions are recorded in `docs/`, not in chat; product code never names an agent, a decision written into code says "قرار تنفيذي" with its date, and the owner's name appears only where the decision is his | project convention, `CLAUDE.md` "Memory" |

## 9. What has landed

`main` at `2057bbe` (10 December 2026). Everything below is on it, reviewed and signed.

- **Foundation**: auth (session + CSRF for the web, JWT for mobile), branches, roles and the
  permission matrix, audit log, notifications, login lockout and throttling, the app shell.
- **Patients**: centre-wide identity with a per-branch file number, Arabic and phone search,
  duplicate rules (national ID always refuses, phone can be overridden for family or a shared
  number), the medical block behind its own permission, x-rays and documents with magic-byte
  validation, DICOM preview rendered at upload, insurance cards that warn on expiry.
- **Appointments**: doctor-based booking on a 15-minute grid, doctor hours, chairs and daily clinics
  from settings, no double booking enforced by a database constraint, the eight visit statuses, the
  daily waitlist, postponed visits that keep one live visit per patient.
- **Chart and money**: the two odontograms (permanent 1-8, primary A-E), findings, treatment plans,
  completing a procedure with its price and split frozen, the bill that a completion issues, and
  undo by opposite line with its two-person queue. Invoicing, payments, discounts, shifts and
  counters, deposits, patient credit, refunds and statements are built to `docs/MONEY-RULES.md`;
  the pieces that file records as not built are listed under its "Not built here (recorded)".
- **Insurance and claims**: companies and other payers with coverage, per-procedure approval
  requests and the reviewer's desk, the four claim colours, claim batches the reviewer pulls when he
  chooses (no fixed monthly cycle), answered line by line, with the unpaid part of an answered line
  moving to the patient once, late approvals, and rejection moved to the patient.
- **Deposits, credit and refunds**: deposits applied at issue, patient credit from a refund or an
  overpayment applied to the next invoice, the remainder refundable through the existing
  four-eyes refund path, a retraction that gives the credit and the deposit back.
- **Reports, home and CRM**: the read-only reports screen, the home screen with what waits on you,
  and the small CRM screen for contacts and complaints.
- **Screens**: login, home, appointments, patient search, new patient, patient file (tabs), invoice
  list, invoice, shift, shift review, approvals, refunds queue, undo queue, claims, CRM,
  notifications, settings (companies, permissions, prices, branches, appointment settings),
  statement, password. Router: `frontend/src/App.tsx`.
- **Engineering**: the review gate and its scripts, the no-skip gate, gitleaks, the compose job that
  proves `make demo` from a clean clone, the demo seeds, and a CSP with HSTS on the page.

## 10. Open and deferred

Nothing here is a surprise to the owner; each line says where it is recorded.

**Not done, decided to defer**

- **Content-Security-Policy tightening.** The page carries a CSP now, with `style-src
  'unsafe-inline'` and `script-src 'self'`. Removing the inline-style allowance (hashes or nonces)
  is not done. HSTS is one year without `includeSubDomains`, deliberately, until the domain is
  verified (`frontend/nginx/default.conf`, `docs/ARCHITECTURE.md` s10, `docs/SECURITY.md` s11).
- **Five numeric filters ignore a junk value instead of refusing it.** `?patient=abc` and its
  neighbours fall through the `isdigit()` guard and answer the unfiltered list, where the rest of
  the API answers 400. Locations: `backend/apps/billing/api/views.py` lines 374 and 377 (the refund
  queue's `patient` and `invoice`), 504 (receipt `payment`), 614 (shift `branch`), and
  `backend/apps/appointments/api/views.py` line 71 (counters `branch`). The helper that answers 400
  is `backend/apps/core/params.py`, used by the four that were fixed on 9 December.
- **Background jobs.** Celery and Redis are deferred; nothing may be pushed into the request cycle
  to get around it (`docs/ARCHITECTURE.md` s8).
- **MFA, password reset, mypy.** Not built (`docs/ARCHITECTURE.md` s10).

**Built in the spec, not in the code**

- Lab, stock and imprest, expenses, HR and attendance (including the fingerprint device model, still
  an open question in `docs/spec/08-open-questions.md`), the import wizard, ETA e-invoicing, the
  owner's daily summary, the WhatsApp notifications, and the patient-facing pieces. `docs/ARCHITECTURE.md`
  s2 is the map.
- **A4/A5 server-rendered PDF documents** (WeasyPrint from Django templates, `docs/ARCHITECTURE.md`
  s8). No PDF library is in `backend/requirements/`, there is no `backend/templates/`, and no service
  renders one. The only printing that exists is the 80 mm thermal receipt, and it is client-side.
- From `docs/claims-gap-list.md`, which was read at `ebd58a2` and is now behind the code in places:
  a claim report per company in reports (today only a claimed figure inside receivables), a document
  kind so the approval or transfer letter is recognised as one, withdrawing a claim from a batch
  (the batch states are open, sent, paid, partial and late), and a classified administrative
  rejection. Per-line answers and the shortfall have since been built, so check the code before
  trusting a line in that file.

**Checks and trials not yet done**

- **A pass over the frontend screens** has not been done, and the owner postpones appearance work
  until he has tried the app (9 December). Functional defects are fair game; layout and cosmetic
  work waits for his word.
- **A first real claim batch** has not been run with a company. The flow is built and tested; the
  first trial with a company's reviewer is still ahead.
- **`NUM_PROXIES` in production** is 2 (platform edge, then nginx) and has not been confirmed against
  real login audit rows. If those rows show the edge's address instead of the user's, that is the
  setting to revisit (`docs/ARCHITECTURE.md` s10, `docker-compose.yml`).
- **Uploaded-file previews** (the DICOM PNG and a PDF in the patient file) have been exercised in
  tests, not on the deployed build.
- **Backups.** `docs/SECURITY.md` s13 asks for a daily dump, encrypted offsite storage and a monthly
  scripted restore test. None of that is set up on the current production database, so it is not yet
  safe for real data.
- **Uploaded patient files do not survive a redeploy.** They are written under `MEDIA_ROOT` on the
  app container's own disk (`docs/SECURITY.md` s6), and that disk is ephemeral on the current host.
  A mounted volume or object storage comes before real files.
- **Data residency is undecided.** `docs/SECURITY.md` s9 says host the production database and its
  backups inside Egypt unless the owner has legal advice otherwise; the current host has no Egypt
  region. Fine for synthetic data, the owner's decision before real patients.
- **An open product question**: how the invoice discount splits against a corporate patient's share
  on the statement (`docs/spec/08-open-questions.md`). Until the owner decides, the statement prints
  the discount in full and does not split it.

## 11. Working rules for any agent in this repo

1. Read `CLAUDE.md` and this file first, then the standards doc for the layer you are touching, and
   `docs/MONEY-RULES.md` before anything that touches money.
2. **Never write a secret into any file.** No password, token, API key, connection string or vault
   link, in code, tests, fixtures, docs, screenshots or a commit message. The repository is public.
   Secrets are environment variables on the host.
3. **Never change money behaviour on your own reading.** `docs/MONEY-RULES.md` is binding; a change
   to it needs the owner's own words, and a rule you cannot find there is a question, not a licence.
4. **Never merge and never deploy.** Work on a branch, hand it to the reviewer, and let the owner
   decide. No agent touches a live service or the production database.
5. **Nothing lands without the reviewer's form** in `docs/reviews/<sha>.md`, signed by someone who is
   not the author and shares no identity with them (section 5). A green run is not a review.
6. **Appearance work is postponed** by the owner until he has tried the app. If a functional fix
   needs a layout change, say why before making it.
7. **No real patients** until the owner says the system is 100% complete. Synthetic data only, marked
   `DEMO`.
8. **Verify claims against raw command output.** Report what you ran and what you did not run; never
   report a suite as green that you did not see finish.
9. **Leave a test behind** for any logic with a branch, loop, parser, money or permission, and make
   sure the test fails when its guard is removed.
10. **Record decisions in `docs/`**, not in chat. Never put an agent's name in product code; a
    decision written into code says "قرار تنفيذي" with its date, and the owner's name only where the
    decision is his.

## 12. Where to read next

| You are about to | Read |
| --- | --- |
| Add a module or understand the shape | `docs/ARCHITECTURE.md` |
| Write backend code | `docs/BACKEND_STANDARDS.md`, then `docs/SECURITY.md` |
| Write frontend code | `docs/FRONTEND_STANDARDS.md`, then `docs/UI_UX.md` |
| Touch money | `docs/MONEY-RULES.md` |
| Touch auth, permissions, uploads, patient data | `docs/SECURITY.md` |
| Write tests or close a phase | `docs/TESTING.md` |
| Review a merge | `docs/CODE_REVIEW.md` |
| Know what the product should do | `docs/spec/` (the Notion mirror; it wins on product behaviour) |
| Know what the insurance model still lacks | `docs/claims-gap-list.md` |
| Run the app for a look | `README.md`, `make demo` |
