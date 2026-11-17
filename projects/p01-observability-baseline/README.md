# Project 1: Observability and measurement baseline

**Goal:** See what the agent does and measure how good it is before improving anything.

**Builds on:** p00 (`rag_agent_v0.py`, the LangChain 1.x version)

**Done when:** a baseline number, e.g. recall@5 and answer accuracy.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p00-course-rag-agent/rag_agent_v0.py projects/p01-observability-baseline/rag_agent_v1.py
```

## Tracing tool

**Langfuse**, connected through its LangChain `CallbackHandler`. See the Observability row in the root README for alternatives.

- Why: the most widely used open-source LLM observability tool, not tied to LangChain, and it also covers datasets and evals (used again in p07).
- Where it runs: self-hosted, from Langfuse's official compose file in [`infra/langfuse/`](../../infra/langfuse/docker-compose.yml) (ClickHouse, MinIO, Redis, Postgres), kept apart from the root `docker-compose.yml`. Start it with `make langfuse-up`, then open http://localhost:3000 (login and API keys are in `infra/langfuse/.env`).
- Learn along the way: the OpenTelemetry concepts Langfuse is built on (trace, span, attributes). They carry over to every other tool.

## Run

```bash
uv run --package p01-observability-baseline python projects/p01-observability-baseline/rag_agent_v1.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
