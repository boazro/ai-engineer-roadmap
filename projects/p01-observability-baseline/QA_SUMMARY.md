# p01: Q&A summary

## 0. Start everything again
```bash
orb start                 # start OrbStack (Docker); or open the OrbStack app
make langfuse-up          # from the repo root: start Langfuse in the background
open http://localhost:3000   # Langfuse UI (login is in infra/langfuse/.env)
ollama list               # check Ollama is running (llama3.2, nomic-embed-text)
```
Run the agent or the eval:
```bash
uv run --package p01-observability-baseline python projects/p01-observability-baseline/rag_agent_v1.py
cd projects/p01-observability-baseline && uv run python eval.py
```
Stop: `make langfuse-down` (data is kept), then `orb stop`.

## 1. Goal
The agent works, but we can't see inside it or say how good it is. p01 adds two things: **see** (tracing in Langfuse) and **measure** (`eval.py` on a golden set). Without a baseline, you can't tell whether a change helped.

## 2. Tracing concepts (OpenTelemetry)
- **trace** = one run, question → answer (like one HTTP request).
- **span** = one step in it: model call (**GENERATION**), tool or search (**TOOL / RETRIEVER**), internal step (**CHAIN**, skip it).
- Sentry records only errors. Langfuse records **every** run, because an agent's bug is a wrong answer, not a crash.

## 3. Tools chosen
- **Langfuse**: open source, self-hosted, not tied to LangChain (alternatives: LangSmith, Phoenix).
- **OrbStack**: a lighter Docker for Mac.

## 4. Code
```python
handler = CallbackHandler()
rag_agent.invoke({...}, config={"callbacks": [handler]})
get_client().flush()
```
- The callback **observes** every step, including the retriever. Middleware **changes behavior** (e.g. `ModelCallLimitMiddleware`).
- Pass it in `invoke` (per run), not in `create_agent` (what the agent is).

## 5. What to look at in Langfuse
Tracing → Traces → open a trace:
1. `retriever_tool`: is the answer in the 5 chunks?
2. `ChatOllama`: how many calls (10 = a loop), time, tokens.
3. The final answer.

Answer not in the chunks → retrieval problem. In the chunks but wrong → model or prompt problem.

## 6. Evals and the golden set
- A unit test is pass/fail. An eval is a 0–1 score on a probabilistic output.
- Golden set fields: `source_pages` → recall@5, `must_contain` → keywords, `expected_answer` → LLM judge, `type` → breakdown (fact / multi_hop / unanswerable).

## 7. recall@5
- Share of the needed pages found in the top 5 chunks. Need {0,1}, got {0,2,3} → 0.5.
- Recall = how many fish you caught. Precision = how much of the net is fish.
- Our 1.00 means nothing: only 9 chunks in total.

## 8. `eval.py`
- Per question: run the agent → 3 scores → `create_score` on the trace.
- pandas: `groupby("type").mean()` gives the per-type table.
- Ingestion is idempotent (hash IDs), so reruns don't add duplicate chunks.

## 9. Lessons
- Judge score: baseline 0.80, fixed prompt 0.78. **Noise** is about 0.05, so no real change.
- The average hid two effects: multi_hop improved, but llama3.2 started writing tool calls as text.
- A 3B judge makes mistakes. Use a stronger judge.
- Next: qwen3:8b, a stronger judge, a bigger document (p02).
