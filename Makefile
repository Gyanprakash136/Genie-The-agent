.PHONY: setup dev-backend dev-frontend lint format typecheck test test-unit test-integration test-frontend coverage docker-build docker-up docker-down check dataset-provision dataset-validate dataset-seed dataset-report

BACKEND_DIR := apps/backend
FRONTEND_DIR := apps/frontend
PNPM := pnpm

setup:
	cd $(BACKEND_DIR) && uv sync
	cd $(FRONTEND_DIR) && $(PNPM) install

dev-backend:
	cd $(BACKEND_DIR) && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd $(FRONTEND_DIR) && $(PNPM) dev

# Non-mutating validation checks
lint:
	cd $(BACKEND_DIR) && uv run ruff check . && uv run ruff format --check .
	cd $(FRONTEND_DIR) && $(PNPM) lint && $(PNPM) format:check

# Mutating code formatting
format:
	cd $(BACKEND_DIR) && uv run ruff check --fix . && uv run ruff format .
	cd $(FRONTEND_DIR) && $(PNPM) format

typecheck:
	cd $(BACKEND_DIR) && uv run mypy app
	cd $(FRONTEND_DIR) && $(PNPM) typecheck

test-unit:
	cd $(BACKEND_DIR) && uv run pytest tests/unit

test-integration:
	cd $(BACKEND_DIR) && uv run pytest tests/integration

test-frontend:
	cd $(FRONTEND_DIR) && $(PNPM) test

test: test-unit test-frontend

coverage:
	cd $(BACKEND_DIR) && uv run pytest tests/unit --cov=app --cov-report=term-missing

docker-build:
	docker compose build

docker-up:
	docker compose up -d

docker-down:
	docker compose down

dataset-provision:
	uv run --project $(BACKEND_DIR) python scripts/provision_dataset.py

dataset-validate:
	cd $(BACKEND_DIR) && uv run python ../../scripts/seed_dataset.py --validate-only

dataset-seed:
	cd $(BACKEND_DIR) && uv run python ../../scripts/seed_dataset.py

dataset-report:
	cd $(BACKEND_DIR) && uv run python ../../scripts/seed_dataset.py --validate-only

check: lint typecheck test
