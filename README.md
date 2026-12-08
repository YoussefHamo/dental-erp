# Dental ERP - Engineering Foundation Pack

This pack is the engineering layer of the product. The product spec lives in Notion
(Egyptian Arabic); these documents do not restate product decisions, they define how
the product is built and reviewed. When a rule here and the Notion spec disagree about
what the product does, the Notion spec wins and this pack is updated.

**Status:** foundation slice built (auth, branches, roles, audit log, login, app shell).
No feature module exists yet. See "Running it" below and `docs/ARCHITECTURE.md` s10.

## Stack (already decided)

- Backend: Django + Django REST Framework
- Frontend: React + TypeScript
- Database: PostgreSQL
- Shape: modular monolith, one Django project with one app per domain module
- Deployment: one center with 6 branches, designed for possible resale to other centers

## Reading order by job

| You are about to... | Read first | Then |
| --- | --- | --- |
| Start the repo / add a module | `docs/ARCHITECTURE.md` | `docs/BACKEND_STANDARDS.md` |
| Write any backend code | `docs/BACKEND_STANDARDS.md` | `docs/SECURITY.md` |
| Write any frontend code | `docs/FRONTEND_STANDARDS.md` | `docs/UI_UX.md` |
| Build or restyle a screen | `docs/UI_UX.md` | `skills/ui-ux-pro.md` |
| Touch auth, permissions, files, money, or patient data | `docs/SECURITY.md` | `skills/security-hardening.md` |
| Write tests or finish a phase | `docs/TESTING.md` | `skills/testing-and-qa.md` |
| Review a merge (human or agent) | `docs/CODE_REVIEW.md` | the standards doc for that layer |
| Build an Arabic/RTL screen | `docs/UI_UX.md` | `skills/arabic-rtl-ui.md` |

## Using the skills

`skills/` contains one loadable instruction set per agent skill. A build agent loads the
skill matching its task at the start of the task, follows its rules while working, and
runs the self-check at the end of the skill before reporting done. A skill never
overrides the docs: the docs are the rules, the skills are how to apply them well.

| Skill file | Load when the task is... |
| --- | --- |
| `skills/ui-ux-pro.md` | Any visual/UX build or polish pass |
| `skills/frontend-standards.md` | Any React/TypeScript work |
| `skills/backend-standards.md` | Any Django/DRF work |
| `skills/security-hardening.md` | Auth, permissions, uploads, money movement, patient data |
| `skills/testing-and-qa.md` | Writing tests, closing a phase, verifying a fix |
| `skills/arabic-rtl-ui.md` | Any screen rendered in Arabic or any RTL layout work |

## Ground rules for every contributor (human or agent)

1. Every rule in `docs/` is binding. If a rule blocks the work, raise it; do not route
   around it silently.
2. Server-side permission checks on every endpoint. The UI hiding a button is not a
   permission.
3. Money is Decimal, never float. Quantities in stock are integers or Decimal with a
   stated unit, never float.
4. No raw SQL. The ORM and the service layer own data access.
5. Soft delete and audit fields on every business record.
6. Arabic-first UI, full RTL. English is optional and never a reason to break RTL.
7. A phase is not done until the definition of done in `docs/TESTING.md` passes.


## Try it (demo, needs only Docker)

Everything stays on your own computer: the app listens on `localhost` only (127.0.0.1) and the data is made up.
You need Docker Desktop (or Docker Engine with the compose plugin), started, and this folder
(`git clone`, or "Download ZIP" on GitHub and unzip). You do not need make, Python or Node.

1. Open a terminal in this folder (Windows: PowerShell or Command Prompt, macOS/Linux: any terminal).
2. Run these three commands, one at a time. The second builds the images and takes a few minutes the first time.
   ```
   docker compose -f docker-compose.setup.yml run --rm setup
   docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build -d --wait --wait-timeout 300
   docker compose exec -e DEMO_USERS_ENABLED=1 -e DEMO_DATABASE_CONFIRMED=1 api python manage.py seed_demo
   ```
   (If you have `make`, `make demo` does exactly these three.)

   That gives you users, prices and a couple of bills, but no branch day. `make demo-day` builds one:
   600 patients by default (612 rows once the cancellations on top are counted, 115 issued bills,
   about 7,550.00 collected), and one patient deliberately left owing so the close refusal and its
   reason box are in the data. `PATIENTS=60` gives a small day for a quick look. The date is the
   Cairo date. Run the day before `seed_demo_schedule`: a date holds one branch's day.
3. Open http://localhost:8080 in a browser.
4. Log in with an employee id from the table below. The password is the `DEMO_USER_PASSWORD=` line in the
   `.env` file created in this folder (it starts with a dot, so it may be hidden: open it with a text editor,
   or run `Select-String DEMO_USER_PASSWORD .env` in PowerShell, `findstr DEMO_USER_PASSWORD .env` in
   Command Prompt, or `grep DEMO_USER_PASSWORD .env` elsewhere).
5. To stop: `docker compose down`. To start again from nothing: `docker compose down -v`, delete `.env`, repeat step 2.

| Employee id | Role |
| --- | --- |
| EMP-1042 | Reception (branch MI, has an open shift) |
| EMP-2001 | Branch manager (MI, SM, NS) |
| EMP-3001 | Accountant |
| EMP-4001 | Doctor |

The demo adds 6 invented patients (their source is marked `DEMO`), two doctors with working hours and a day of
appointments, a price list, an open cash shift and one issued invoice with a part payment. Running the last
command again adds no second copy, and it sets every demo account's password to the current
`DEMO_USER_PASSWORD`. It never touches an owner account: the owner of a real centre keeps his own
password, and a database that has no owner yet gets a placeholder one, `EMP-CENTRE-OWNER`, with the
demo password. `DEMO_USERS_ENABLED=1` and `DEMO_DATABASE_CONFIRMED=1` are set for that one command
only - the second says the database is a demo one, and nothing infers it from the settings. Do not
use the demo on a real server.

### Giving a demo database its real owner

The demo seed creates a placeholder owner (`EMP-CENTRE-OWNER`, "مالك المركز التجريبي") only when the
database has no owner at all, and gives it the demo password. Before a demo database is promoted, or
used for anything real, run:

```
OWNER_PASSWORD='...' python manage.py seed_owner --username <sign-in> --full-name '<owner name>'
```

`seed_owner` adopts that account rather than making a second one: the row and the staff id
`EMP-CENTRE-OWNER` stay, and the username, display name and password are replaced, so the demo
password stops working. The staff id stays because `--employee-id` applies only when the account is
created, and the staff screen cannot change it; if the id matters, run `seed_owner` on a database
that has no owner yet, so the account is created with the id you want. Until `seed_owner` has run, a
promoted demo database carries an owner-role account whose password is the one the seed printed. That
is the step that ends it.

## Running it

Docker (full stack, serves the app on http://localhost:8080):

```
make up          # creates .env with generated secrets, builds, starts, seeds centre/branches/roles
make seed-demo   # optional, local only: EMP-1042 reception, EMP-2001 manager, EMP-3001 accountant
```

The demo password is the generated `DEMO_USER_PASSWORD` in `.env`. Nothing seeds on container start.
`.env.example` ships no secrets; the app refuses to boot in production with a short or placeholder key.
`TLS_ENABLED` defaults to 1 (HTTPS-only cookies and redirect); `.env.example` sets 0 for localhost.

Native: `make setup`, point `DATABASE_URL` at a Postgres, then `cd backend && python manage.py migrate && python manage.py seed_core`,
`python manage.py runserver`, and `cd frontend && npm run dev` (Vite proxies `/api` to `127.0.0.1:8000`).
Tests: `make test`. Lint: `make lint`. Audits: `make audit`.
