.DEFAULT_GOAL := help

.PHONY: help setup dev test test-parallel test-cov lint fmt typecheck check install sync lock docker clean reset-db

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

setup: ## First-time setup (install deps + create .env)
	uv sync
	@if [ ! -f .env ]; then \
		cp .env.example .env 2>/dev/null || touch .env; \
		ADMIN_TOKEN=$$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))'); \
		COOKIE_SECRET=$$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))'); \
		sed -i.bak "s|^ROUTER_ADMIN_TOKEN=change-me.*|ROUTER_ADMIN_TOKEN=$$ADMIN_TOKEN|" .env 2>/dev/null || true; \
		sed -i.bak "s|^ROUTER_COOKIE_SECRET=change-me.*|ROUTER_COOKIE_SECRET=$$COOKIE_SECRET|" .env 2>/dev/null || true; \
		rm -f .env.bak; \
		echo "Created .env with secure tokens"; \
	fi
	@mkdir -p data
	@echo "\n✅ Setup complete. Edit .env with your provider API keys, then run: make dev"

dev: ## Run dev server with hot-reload
	uv run uvicorn app.main:app --reload --port 6001

test: ## Run tests (stop on first failure)
	uv run pytest tests/ -x -q

test-parallel: ## Run tests in parallel
	uv run pytest tests/ -x -q -n auto

test-cov: ## Run tests with coverage report
	uv run pytest tests/ --cov=app --cov-report=term-missing -n auto

lint: ## Run linter + format check
	uv run ruff check .
	uv run ruff format --check .

fmt: ## Format code
	uv run ruff format .

typecheck: ## Run type checker
	uv run pyright app/

check: lint typecheck test ## Run lint + typecheck + tests

install: ## Install all dependencies
	uv sync

sync: ## Sync lockfile and install
	uv lock && uv sync

lock: ## Regenerate lockfile
	uv lock

docker: ## Build and run via Docker Compose (auto-detects ~/.aws for Bedrock)
	@COMPOSE_FILES="-f docker-compose.yml"; \
	if [ -d "$$HOME/.aws" ]; then \
		echo "Detected ~/.aws — mounting for Bedrock SSO credentials"; \
		COMPOSE_FILES="$$COMPOSE_FILES -f docker-compose.aws.yml"; \
	fi; \
	docker compose $$COMPOSE_FILES up -d --build

clean: ## Remove caches and build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf build/ dist/ *.egg-info .pytest_cache .ruff_cache

reset-db: ## Delete databases (recreated on next run)
	rm -f data/*.sqlite data/*.db
	@echo "Databases deleted. They will be recreated on next server start."
