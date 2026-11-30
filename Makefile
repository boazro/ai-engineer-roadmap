.PHONY: help setup lint format typecheck test check up down run eval-gate langfuse-up langfuse-down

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

test: ## Run all tests (passes when no project has tests yet)
	uv run pytest || [ $$? -eq 5 ]

eval-gate: ## p07: run the LLM regression gate locally before merging (needs Ollama)
	uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/gate.py v1

check: lint typecheck test ## Run everything CI runs
	uv run ruff format --check .

up: ## Start local infra (qdrant, postgres, redis)
	docker compose up -d

down: ## Stop local infra
	docker compose down

langfuse-up: ## Start self-hosted Langfuse (UI: http://localhost:3000)
	docker compose -f infra/langfuse/docker-compose.yml -p langfuse up -d

langfuse-down: ## Stop self-hosted Langfuse
	docker compose -f infra/langfuse/docker-compose.yml -p langfuse down

F ?= rag_agent_v$(shell echo $(P) | sed -E 's/^p0*([0-9]+).*/\1/').py
run: ## Run a project script: make run P=p01-observability-baseline [F=eval.py]
	uv run --package $(P) python projects/$(P)/$(F)
