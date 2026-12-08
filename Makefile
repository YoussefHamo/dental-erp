.PHONY: help setup up down logs test lint backend-test frontend-test audit seed-demo demo demo-day
PY ?= python3

help:
	@echo "make setup     - venv + npm ci (needs Postgres: see backend/config/settings/test.py env)"
	@echo "make up/down   - docker compose stack (copy .env.example to .env first)"
	@echo "make demo      - up, then seed synthetic demo data (localhost only)"
	@echo "make demo-day  - one branch's full day on top of the demo (patients, drawers, bills)"
	@echo "make test      - backend and frontend tests"
	@echo "make lint      - ruff, eslint, tsc"
	@echo "make audit     - pip-audit and npm audit"

.env:
	docker compose -f docker-compose.setup.yml run --rm setup

setup:
	$(PY) -m venv .venv
	.venv/bin/pip install --require-hashes -r backend/requirements/dev.txt
	cd frontend && npm ci

up: .env
	docker compose up --build -d --wait --wait-timeout 300
	docker compose exec api python manage.py seed_core

# Explicit, local only: needs DEMO_USER_PASSWORD in .env. DEMO_DATABASE_CONFIRMED=1 is the statement
# that the database in front of you is a demo one; the seeds refuse without it.
seed-demo:
	docker compose exec -e DEMO_USERS_ENABLED=1 -e DEMO_DATABASE_CONFIRMED=1 -e DEMO_USER_PASSWORD="$$(grep ^DEMO_USER_PASSWORD= .env | cut -d= -f2)" api python manage.py seed_demo_users

# One command for a click-through: start the stack, then seed synthetic demo data. Localhost only.
demo: .env
	docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build -d --wait --wait-timeout 300
	docker compose exec -e DEMO_USERS_ENABLED=1 -e DEMO_DATABASE_CONFIRMED=1 api python manage.py seed_demo
	docker compose exec -e DEMO_USERS_ENABLED=1 -e DEMO_DATABASE_CONFIRMED=1 api python manage.py seed_demo_chart_money
	@echo "Open http://localhost:8080 . The password is DEMO_USER_PASSWORD in the .env file."

# The demo above has users, prices and a couple of bills, but no branch day. A day is a separate
# step and it comes before the schedule, because a date holds one branch's day (Main, 6 Dec).
# The password is passed in the same way seed-demo passes it: the container only has it when
# docker-compose.demo.yml is in the stack, and this target must work on a stack `make up` started.
# The day is the Cairo day, not the host's: between midnight and 02:00 here, the host is still
# yesterday in Cairo.
# seed_demo_day also leaves one patient owing, so the close refusal and its reason box are there
# to click through rather than only in a test.
demo-day: .env
	docker compose exec -e DEMO_USERS_ENABLED=1 -e DEMO_DATABASE_CONFIRMED=1 -e DEMO_USER_PASSWORD="$$(grep ^DEMO_USER_PASSWORD= .env | cut -d= -f2)" api python manage.py seed_demo_day --branch $${BRANCH:-MI} --date $${DAY:-$$(TZ=Africa/Cairo date +%F)} --patients $${PATIENTS:-600}

down:
	docker compose down

logs:
	docker compose logs -f

backend-test:
	cd backend && ../.venv/bin/pytest

frontend-test:
	cd frontend && npm test

test: backend-test frontend-test

lint:
	cd backend && ../.venv/bin/ruff check . && ../.venv/bin/ruff format --check .
	cd frontend && npm run lint && npm run typecheck

audit:
	.venv/bin/pip-audit -r backend/requirements/base.txt --require-hashes
	cd frontend && npm audit --audit-level=high
