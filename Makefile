.PHONY: help setup up down logs test lint backend-test frontend-test audit seed
PY ?= python3

help:
	@echo "make setup     - venv + npm ci (needs Postgres: see backend/config/settings/test.py env)"
	@echo "make up/down   - docker compose stack (copy .env.example to .env first)"
	@echo "make test      - backend and frontend tests"
	@echo "make lint      - ruff, eslint, tsc"
	@echo "make audit     - pip-audit and npm audit"

.env:
	cp .env.example .env
	@echo "Created .env. Edit the secrets before 'make up'."

setup:
	$(PY) -m venv .venv
	.venv/bin/pip install --require-hashes -r backend/requirements/dev.txt
	cd frontend && npm ci

up: .env
	docker compose up --build -d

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
