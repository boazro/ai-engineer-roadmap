# Project 5: Guardrails, text-to-SQL that blocks destructive queries

**Goal:** Add a text-to-SQL tool protected by defense in depth (DB permissions, AST checks, input/output filters, HITL).

**Builds on:** p04

**Done when:** 100% of red-team attacks blocked, with the false-positive rate reported.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p04-agent-memory-hitl/*.py projects/p05-sql-guardrails/
```

## Run

```bash
uv run --package p05-sql-guardrails python projects/p05-sql-guardrails/agent.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
