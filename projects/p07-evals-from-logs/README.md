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

## Pipeline

```bash
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/export_traces.py   # Langfuse -> raw JSONL
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/clean_traces.py    # drop, redact PII, dedupe
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/build_dataset.py v1  # freeze datasets/v1.json
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/judge.py v1        # grade with the judge
uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/agreement.py v1 claude  # judge vs reference labels
make eval-gate                                                                               # the regression gate
```

## CI ($0)

- **Every PR (GitHub's free runners):** `tests/test_eval_logic.py` tests the code-only parts the score depends on (citations check, verdict parsing, kappa, dataset tamper check, PII redaction). No models, under a second.
- **Before merging a change to the agent (your machine):** `make eval-gate`. It needs Ollama with llama3.2 + qwen3:8b and chroma_db, which free runners for a private repo (2 CPUs, 7 GB, no GPU) can't run in a reasonable time.

## Results

| Metric | Value | Notes |
|---|---|---|
| Traces exported | 30 | chat traces with a real-use tag (p06/p07 cli/api), last 30 days |
| Dataset v1 | 27 items | after dropping errors and duplicates; PII redacted; sha256 `0aa446c3…` |
| Judge v1 agreement | kappa 0.33 | passed "hi" with a CONTRADICT verdict |
| Judge v2 agreement | accuracy 0.89, kappa 0.66 | vs Claude reference labels (not human); optimistic: rubric was tuned on these items |
| Baseline pass rate | 7/27 = 0.259 | `baselines/v1.json`, judge v2, tolerance 0.05 |
| Same code, second run | 0.259, 0 flips | GATE: PASS (no noise at temperature 0) |
| Prompt without "always search" | 0.259, 1 flip each way | GATE: PASS: llama3.2 still searched, so not a real regression |
| Prompt bug "always SUPPORT" | 11/27 = 0.407, 2 down, 6 up | GATE: PASS: **missed**. Most v1 claims are true, so SUPPORT is often right, and the judge is too kind (passed "cancer" → SUPPORT) |

**Known gap:** v1 has almost no claims whose right answer is CONTRADICT, so a "say yes to everything" bug scores *higher*. The fix is a v2 set with known-false claims (canaries) that must not get SUPPORT.

## Chat picker (apps/web)

The `apps/web` project picker calls this server on port 8001 (as in `projects.json`). Needs `.env` with `API_KEY` (the same key `apps/web` sends), Ollama running, and `chroma_db` (from `load_scifact.py`).

```bash
uv run --package p07-evals-from-logs uvicorn server:app --app-dir projects/p07-evals-from-logs --port 8001
```

| Check | Result |
|---|---|
| Server starts on port 8001 | ✅ `startup complete` |
| `POST /chat/stream` (aspirin claim) | ✅ `data: {"thread_id": …}`, then `{"token": …}` per token, then `data: [DONE]` |
