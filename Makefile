.DEFAULT_GOAL := help

.PHONY: help dev test test-parallel test-cov lint fmt typecheck check install sync lock docker

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

dev: ## Run dev server with hot-reload
	uv run uvicorn app.main:app --reload --port 5001

test: ## Run tests (stop on first failure)
	uv run pytest tests/ -x -q

test-parallel: ## Run tests in parallel
	uv run pytest tests/ -x -q -n auto

test-cov: ## Run tests with coverage report
	uv run pytest tests/ --cov=app --cov-report=term-missing -n auto

lint: ## Run linter
	uv run ruff check app/ tests/

fmt: ## Format code
	uv run ruff format app/ tests/

typecheck: ## Run type checker
	uv run pyright app/

check: lint typecheck test ## Run lint + typecheck + tests

install: ## Install all dependencies
	uv sync

sync: ## Sync lockfile and install
	uv lock && uv sync

lock: ## Regenerate lockfile
	uv lock

docker: ## Build Docker image
	docker build -t very-open-router .
