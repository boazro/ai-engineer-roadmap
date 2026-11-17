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

Evaluate against the golden set (25 questions); scores are also attached to each Langfuse trace:

```bash
cd projects/p01-observability-baseline && uv run python eval.py   # saves results/baseline.json
```

## Results

Baseline: `llama3.2` (agent and judge), `nomic-embed-text`, chunk 1000/200, k=5. Full rows in [`results/baseline.json`](results/baseline.json).

| Metric | fact (17) | multi_hop (5) | unanswerable (3) | All (25) |
|---|---|---|---|---|
| recall@5 | 1.00 | 1.00 | - | 1.00 |
| must_contain | 0.88 | 0.40 | - | 0.77 |
| LLM judge (correct=1, partial=0.5) | 0.88 | 0.70 | 0.50 | 0.80 |

What the numbers say:

- **recall@5 = 1.00 tells us little.** The PDF has 4 pages and only 9 chunks, so the top 5 covers more than half the store. Retrieval needs a larger corpus or a stricter metric (p02).
- **Answers fail, not retrieval.** q14 and q22 made 0 tool calls: the system prompt still talks about "Stock Market Performance in 2024", so the model decided the question was off-topic and didn't search. q21 found the right numbers but did the arithmetic wrong.
- **The judge is weak.** `llama3.2` (3B) marked all three "not in the document" answers PARTIAL, even when the agent correctly said it couldn't find the information. Read the answers before trusting the judge score.
- **Scores are noisy.** Two runs with the same code gave a judge score of 0.84 and 0.80 (q06 and q09 flipped between CORRECT and PARTIAL). A change smaller than ~0.05 is not a real improvement.
