# Project 8: LLMOps, semantic caching

**Goal:** Cut cost with semantic caching and model routing, tuning the threshold against the evals.

**Builds on:** p06, p07

**Done when:** a savings-vs-quality table per threshold and a reasoned threshold choice.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p07-evals-from-logs/*.py projects/p07-evals-from-logs/.env.example projects/p08-semantic-cache/
cp -R projects/p07-evals-from-logs/{datasets,baselines} projects/p08-semantic-cache/
mv projects/p08-semantic-cache/rag_agent_v7.py projects/p08-semantic-cache/rag_agent_v8.py
```

Left out: `label.py` and `agreement.py` (the judge was already calibrated in p07). The dataset `datasets/v1.json` and `baselines/v1.json` come along so we can measure quality per cache threshold.

## Run

```bash
docker compose up -d redis   # Redis Stack (has vector search)
uv run --package p08-semantic-cache python projects/p08-semantic-cache/semantic_cache.py  # cache demo
uv run --package p08-semantic-cache python projects/p08-semantic-cache/rag_agent_v8.py
uv run pytest projects/p08-semantic-cache -q   # cache policy rules (no Redis, no models)
uv run --package p08-semantic-cache python projects/p08-semantic-cache/replay.py  # part 5: cache off vs on
uv run --package p08-semantic-cache python projects/p08-semantic-cache/sweep.py   # part 6: thresholds x judge
uv run --package p08-semantic-cache python projects/p08-semantic-cache/route_eval.py  # part 7: small vs large vs routed
```

## Results

| Metric | Value | Notes |
|---|---|---|
| /chat latency, miss → hit | 20.2 s → 0.02 s | same claim asked twice; a hit makes 0 model calls |
| Distance: paraphrase / opposite claim | 0.051 / **0.022** | threshold 0.1: both hit. The opposite claim ("increases" vs "reduces") got the cached SUPPORT: a false hit |
| Scoped key (model, prompt, tenant, docs) | other model → miss | llama3.2 hit 0.015 s; restart on qwen3:8b → miss 59 s. Demo: other prompt / tenant / docs all miss |
| What not to cache | follow-up, <4 words → bypass; memory/side-effect/unknown tool, no search, bad format → not stored | API: follow-up and "hi" bypassed; CLI: `remember_fact` → not stored. 10 pytest tests |
| Replay of 30 logged messages (threshold 0.1) | 13% hits, ~15% $ saved | 30 -> 26 agent runs; Sonnet 5.5 est. $0.227 -> $0.193. p50/p95 in `results/replay.json` are biased (order effect, see QA_SUMMARY) |
| Opposite claim closer than paraphrase | **11 of 12** probes | opposite 0.022-0.08 (median 0.045), paraphrase 0.065-0.221 (median 0.096) |

### Threshold sweep (`sweep.py`, `results/sweep.json`)

30 logged messages, judge = p07 judge v2 (pass rate without cache 0.267). Probes: 12 claims, each cached, then asked as a paraphrase (hit = right) and as an opposite / other subject (hit = false).

| Distance threshold | Hit rate | $ saved | Judge pass | Quality drop | Verdict flips | Probe paraphrase hits | Probe false hits |
|---|---|---|---|---|---|---|---|
| 0.00 | 7% | 7.2% | 0.267 | 0 | 0 | 0% | 0% |
| 0.02 | 10% | 10.8% | 0.267 | 0 | 0 | 0% | 0% |
| 0.05 | 10% | 10.8% | 0.267 | 0 | 0 | 0% | 33% |
| 0.10 | 13% | 14.9% | 0.267 | 0 | 0 | 58% | 63% |
| 0.15 | 13% | 14.9% | 0.267 | 0 | 0 | 92% | 79% |
| 0.20 | 13% | 14.9% | 0.267 | 0 | 0 | 92% | 92% |
| 0.25 | 20% | 21.8% | 0.267 | 0 | 1 | 100% | 92% |
| 0.30 | 20% | 21.8% | 0.267 | 0 | 1 | 100% | 96% |

The judge sees no drop because the logs hold no near-opposite claims; the probes show the real risk: false hits start at 0.05, before paraphrases hit at all.

### Model routing (`route_eval.py`, `results/route_eval.json`)

30 logged messages, each answered by both models (llama3.2 = small, qwen3:8b = large). Dollars price small as Claude Haiku 5.5 and large as Sonnet 5.5 (we pay $0). Judge: qwen3:8b.

| Arm | Judge pass | % to large | Est. $ | $ per passing answer | p50 s | p95 s |
|---|---|---|---|---|---|---|
| small (today) | 0.30 | 0% | 0.011 | 0.0013 | 10.0 | 14.6 |
| large | **0.93** | 100% | 0.352 | 0.0126 | 43.9 | 56.9 |
| routed (rules) | 0.40 | 10% | 0.053 | 0.0044 | 10.3 | 44.6 |
| oracle (best possible router) | 0.97 | 67% | 0.243 | 0.0084 | 34.8 | 56.9 |

Pass with both: 8; only large: 20; only small: 1. The rules sent 3 messages to large (all 3 then passed), but 17 messages the rules called "simple" also needed large. Short questions aren't easy ones for a 3B model.

## Chat picker (apps/web)

The `apps/web` project picker calls this server on port 8002 (as in `projects.json`). Needs `.env` with `API_KEY` (the same key `apps/web` sends), Ollama running, and `chroma_db` (from `load_scifact.py`).

```bash
uv run --package p08-semantic-cache uvicorn server:app --app-dir projects/p08-semantic-cache --port 8002
```

| Check | Result |
|---|---|
| Server starts on port 8002 | ✅ `startup complete` |
| `POST /chat/stream` (aspirin claim) | ✅ `data: {"thread_id": …}`, then `{"token": …}` per token, then `data: [DONE]` |

With `CACHE_ENABLED=false`, p08 does not need Redis.
