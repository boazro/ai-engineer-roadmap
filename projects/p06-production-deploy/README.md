# Project 6: Production, deploying the agent

**Goal:** Ship the agent: FastAPI + Docker, managed state, CI/CD with evals as a gate, public URL.

**Builds on:** p04, p05

**Done when:** a public URL, auto-deploy on main behind evals, and real user traces.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p05-sql-guardrails/*.py projects/p06-production-deploy/
```

## Run

```bash
uv run --package p06-production-deploy python projects/p06-production-deploy/agent.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
