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
```

## Results

| Metric | Value | Notes |
|---|---|---|
| /chat latency, miss → hit | 20.2 s → 0.02 s | same claim asked twice; a hit makes 0 model calls |
| Distance: paraphrase / opposite claim | 0.051 / **0.022** | threshold 0.1: both hit. The opposite claim ("increases" vs "reduces") got the cached SUPPORT: a false hit |
| Scoped key (model, prompt, tenant, docs) | other model → miss | llama3.2 hit 0.015 s; restart on qwen3:8b → miss 59 s. Demo: other prompt / tenant / docs all miss |
| What not to cache | follow-up, <4 words → bypass; memory/side-effect/unknown tool, no search, bad format → not stored | API: follow-up and "hi" bypassed; CLI: `remember_fact` → not stored. 10 pytest tests |
