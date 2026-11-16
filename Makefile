.PHONY: help setup lint format typecheck test check up down run

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

setup: ## Install all workspace packages and dev tools
	uv sync --all-packages
	uv run pre-commit install

lint: ## Lint with ruff
	uv run ruff check .

format: ## Format and auto-fix with ruff
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## Type-check with pyright
	uv run pyright

test: ## Run all tests
	uv run pytest

check: lint typecheck test ## Run everything CI runs
	uv run ruff format --check .

up: ## Start local infra (qdrant, postgres, redis)
	docker compose up -d

down: ## Stop local infra
	docker compose down

run: ## Run one project: make run P=p01-observability-baseline
	uv run --package $(P) python -m $(subst -,_,$(P))
