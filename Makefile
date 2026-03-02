.PHONY: help setup install lint format test test-unit test-integration smoke run clean reset-db

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

setup: install ## Full dev setup (install deps, create .env if missing)
	@if [ ! -f .env ]; then \
		echo "Creating .env from .env.example..."; \
		cp .env.example .env 2>/dev/null || python -c " \
import secrets; \
print(f'ROUTER_ADMIN_TOKEN={secrets.token_urlsafe(32)}'); \
print(f'ROUTER_COOKIE_SECRET={secrets.token_hex(32)}'); \
print('DATABASE_PATH=./data/router.sqlite'); \
print('OLLAMA_BASE_URL=http://localhost:11434'); \
print('LOG_LEVEL=INFO'); \
" > .env; \
		echo "Created .env — add your provider API keys to it."; \
	fi
	@mkdir -p data

install: ## Install project + dev dependencies
	pip install -e ".[dev]"

# ---------------------------------------------------------------------------
# Quality
# ---------------------------------------------------------------------------

lint: ## Run ruff linter
	ruff check .

format: ## Auto-format code with ruff
	ruff format .
	ruff check --fix .

check: lint ## Lint + format check (CI mode)
	ruff format --check .

# ---------------------------------------------------------------------------
# Testing
# ---------------------------------------------------------------------------

test: ## Run all tests (unit + integration, excludes e2e)
	pytest tests/ --ignore=tests/e2e --ignore=tests/test_daisyui5_migration.py -x -q

test-unit: ## Run unit tests only
	pytest tests/ --ignore=tests/e2e --ignore=tests/integration --ignore=tests/test_daisyui5_migration.py -x -q

test-integration: ## Run integration tests (mocked HTTP, no API keys needed)
	pytest tests/integration/ -x -q

test-cov: ## Run tests with coverage report
	pytest tests/ --ignore=tests/e2e --ignore=tests/test_daisyui5_migration.py --cov=app --cov-report=term-missing -q

smoke: ## Run smoke tests against a running router (requires router at localhost:5001)
	@bash scripts/smoke_test.sh

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

run: ## Start the router (dev mode with reload)
	uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload

run-prod: ## Start the router (production mode)
	uvicorn app.main:app --host 0.0.0.0 --port 5001 --workers 2

# ---------------------------------------------------------------------------
# Maintenance
# ---------------------------------------------------------------------------

clean: ## Remove build artifacts and caches
	rm -rf __pycache__ .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true

reset-db: ## Delete the SQLite databases (will be recreated on next run)
	rm -f data/router.sqlite data/metrics.sqlite
	@echo "Databases removed. They will be recreated on next 'make run'."
