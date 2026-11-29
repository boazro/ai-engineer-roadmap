# Project 7: Evals, a test-set generator from production logs

**Goal:** Generate versioned test sets from production traces, with a calibrated judge and a CI regression gate.

**Builds on:** p06

**Done when:** a log-derived dataset, a judge with known human agreement, and CI that blocks regressions.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p06-production-deploy/*.py projects/p07-evals-from-logs/
```

## Run

```bash
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/rag_agent_v7.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
