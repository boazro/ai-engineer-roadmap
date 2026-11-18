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

## Experiment: prompt fix

The course prompt described a different document than the one we load, so the first change was the system prompt in `rag_agent_v1.py`. Everything else (model, chunking, k, judge) stayed the same.

**Original prompt (baseline):**

```text
You are an intelligent AI assistant who answers questions about Stock Market Performance in 2024 based on the PDF document loaded into your knowledge base.
Use the retriever tool available to answer questions about the stock market performance data. You can make multiple calls if needed.
If you need to look up some information before asking a follow up question, you are allowed to do that!
Please always cite the specific parts of the documents you use in your answers.
```

**New prompt:**

```text
You answer questions about Aetheris Autonomous Systems using its company manual (company overview, products, finances, HR policies, safety protocols).
Always call the retriever tool before answering. Call it again with a different query if the first results don't cover every part of the question.
Answer only from the retrieved text. If the answer is not there, say that the document does not contain this information.
Cite the section you used.
```

**Results** (judge score; full rows in [`results/baseline.json`](results/baseline.json) and [`results/prompt_fix.json`](results/prompt_fix.json)):

| Question type | Original prompt | New prompt | Change |
|---|---|---|---|
| fact (17) | 0.88 | 0.76 | -0.12 |
| multi_hop (5) | 0.70 | 0.90 | +0.20 |
| unanswerable (3) | 0.50 | 0.67 | +0.17 |
| **All (25)** | **0.80** | **0.78** | -0.02 |
| must_contain, all | 0.77 | 0.73 | -0.04 |
| Answers that are raw tool-call JSON | 1 (q22) | 4 (q03, q07, q14, q22) | +3 |

What happened:

- **The prompt helped where it was aimed.** Multi-hop questions improved (q18 and q21 now correct), and "not in the document" answers improved (q25 correct).
- **But llama3.2 broke on tool calling.** For q03, q07 and q14 the model wrote the tool call as text (`{"name": "retriever_tool", "query": ...}`) instead of actually calling the tool, so that JSON became the final answer. The stronger "Always call the retriever tool" instruction made this 3B model's tool-calling less reliable. This is a model limit, not a prompt-content problem.
- **The judge made at least one mistake.** q10 answered correctly ("the hardware warranty is immediately voided") and was graded WRONG.
- **Net: no real change overall** (0.80 → 0.78 is inside the run-to-run noise). The overall number hid two opposite effects. The per-type table and reading the answers showed them.

Next things to try: a model with more reliable tool calling (e.g. `qwen3:8b`, as in `.env.example`), and a stronger judge model than the agent.

## Experiment: qwen3:8b

Same new prompt, chunking and k. Only the model changed: `OLLAMA_MODEL=qwen3:8b` in `.env`. The judge uses the same variable, so it changed too. Full rows in [`results/qwen3.json`](results/qwen3.json). The full run took 20m45s (about 50s per question).

| Metric | llama3.2, original prompt | llama3.2, new prompt | qwen3:8b, new prompt |
|---|---|---|---|
| judge, fact (17) | 0.88 | 0.76 | **0.97** |
| judge, multi_hop (5) | 0.70 | 0.90 | 0.80 |
| judge, unanswerable (3) | 0.50 | 0.67 | 0.67 |
| **judge, All (25)** | **0.80** | **0.78** | **0.90** |
| must_contain, all | 0.77 | 0.73 | 0.91 |
| Answers that are raw tool-call JSON | 1 | 4 | **0** |

What happened:

- **Tool calling is fixed.** No raw-JSON answers. The +0.10 overall is well above the ~0.05 noise.
- **Not a clean comparison.** The agent and the judge both changed. To isolate the agent's effect, fix the judge model separately from the agent.
- **What still fails:**
  - q19: the answer (55 minutes) is in a table that was split across chunks. This is a chunking problem (p02).
  - q25: the agent returned an empty answer. Not investigated yet.
  - q16: a correct answer graded PARTIAL. Another judge mistake.
