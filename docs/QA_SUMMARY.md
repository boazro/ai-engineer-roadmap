# Q&A summary

One running summary for all projects: what we learned, decisions and terms. Add a `## pNN` section per project.

## The roadmap as one RAG process
The repo is an AI engineering roadmap: build a RAG agent and take it to production, measuring every change against a baseline. RAG is the starting point, not the whole repo.

```mermaid
flowchart TD
    S1["1. Index"] --> S2["2. Retrieve"] --> S3["3. Generate"] --> S4["4. Measure"] --> S5["5. Production"]
    S1 --- P1["p00, p02"]
    S2 --- P2["p00, p02"]
    S3 --- P3["p00, p02, p03, p04, p05, p09"]
    S4 --- P4["p01, p02, p07"]
    S5 --- P5["p06, p08"]
```

| Stage | What happens | Projects |
|---|---|---|
| 1. Index | load, chunk, embed, store | p00 (PDF), p02 (SciFact, 5k docs) |
| 2. Retrieve | dense → hybrid (BM25 + RRF) → rerank | p00, p02 |
| 3. Generate (agent) | LLM, tools, memory, citations | p00, p02 (citations), p03 MCP, p04 memory/HITL, p05 SQL guardrails, p09 LoRA |
| 4. Measure | tracing, retrieval metrics, judge, evals from logs | p01, p02 (ablation), p07 |
| 5. Production | deploy, cost, latency | p06, p08 (semantic cache) |

Stage 4 is a loop, not a final step: what you measure decides what you change in stages 1–3.

## p01: Observability and measurement baseline

### Dataset
- **Corpus:** `data/documents/rag_sandbox_test_manual.pdf`, the company manual of Aetheris Autonomous Systems, a fictional company (overview, products, finances, HR policies, safety protocols). 4 pages → 9 chunks (1000/200).
- **Golden set:** `golden_set.json`, 25 hand-written questions: 17 fact, 5 multi_hop, 3 unanswerable. Each has an expected answer, source pages and must-contain keywords.
- **Limit:** too small to test retrieval (top-5 covers more than half the store), so p02 adds SciFact for that.

### 0. Start everything again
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

### 1. Goal
The agent works, but we can't see inside it or say how good it is. p01 adds two things: **see** (tracing in Langfuse) and **measure** (`eval.py` on a golden set). Without a baseline, you can't tell whether a change helped.

### 2. Tools chosen
- **Langfuse**: open source, self-hosted, not tied to LangChain (alternatives: LangSmith, Phoenix).
- **OrbStack**: a lighter Docker for Mac.
- Sentry records only errors. Langfuse records **every** run, because an agent's bug is a wrong answer, not a crash.

### 3. Code
```python
handler = CallbackHandler()
rag_agent.invoke({...}, config={"callbacks": [handler]})
get_client().flush()
```
- Pass the handler in `invoke` (per run), not in `create_agent` (what the agent is).

### 4. What to look at in Langfuse
Tracing → Traces → open a trace:
1. `retriever_tool`: is the answer in the 5 chunks?
2. `ChatOllama`: how many calls (10 = a loop), time, tokens.
3. The final answer.

Answer not in the chunks → retrieval problem. In the chunks but wrong → model or prompt problem.

### 5. Golden set and `eval.py`
- Golden set fields: `source_pages` → recall@5, `must_contain` → keywords, `expected_answer` → LLM judge, `type` → breakdown (fact / multi_hop / unanswerable).
- Per question: run the agent → 3 scores → `create_score` on the trace.
- pandas: `groupby("type").mean()` gives the per-type table.
- Ingestion is idempotent (hash IDs), so reruns don't add duplicate chunks.

### 6. Lessons
- Judge score: baseline 0.80, fixed prompt 0.78. Noise is about 0.05, so no real change.
- The average hid two effects: multi_hop improved, but llama3.2 started writing tool calls as text.
- A 3B judge makes mistakes. Use a stronger judge.
- recall@5 = 1.00 means the test is too easy (k=5 out of 9 chunks), not that retrieval is good. It's test design, not a bug.
- A useful retrieval test needs hundreds or thousands of chunks, including near-duplicates that compete.
- p02 plan: **BEIR SciFact** (~5k docs, 300 queries) for the ablation table, and our manual + golden set as an end-to-end regression check.

## p02: RAG hybrid search

### Dataset
- **Retrieval benchmark: BEIR SciFact**
  - **Corpus:** 5,183 abstracts of biomedical papers (molecular biology, genetics, cancer, immunology, clinical trials, drugs). E.g. "p53 mutation in breast cancer".
  - **Queries:** scientific **claims**, not questions, e.g. "0-dimensional biomaterials show inductive properties." The task: find the abstracts that support or refute the claim (scientific fact-checking).
  - **Why it fits hybrid:** claims are full of exact terms (gene names like p53, ADAR1; drug names) that BM25 matches better than embeddings.
- **Regression check:** the p01 Aetheris manual + `golden_set.json` (unchanged).

### 1. Decisions
- **Two datasets, two jobs.** SciFact → retrieval ablation table. Our manual + `golden_set.json` → end-to-end regression check (judge score must not drop). p01 stays as is.
- **SciFact setup** (`load_scifact.py` in p02): 5,183 abstracts, one document per abstract (no chunking, short texts), Chroma ID = `doc_id` (idempotent). Golden set = 300 test claims + `relevant_doc_ids` from qrels (`score > 0` = relevant). No expected answers, so it scores retrieval only.
- **Retrieval eval** (`eval_retrieval.py`): no agent, no judge → fast and deterministic, so small differences are real. Each retriever is a function `query → ranked doc_ids`; a new table row = a new function.
- **Dense baseline:** recall@5 0.760, recall@10 0.845, MRR@10 0.662, nDCG@10 0.703.
  - recall@10 < 1 → relevant docs missing from the top 10 → hybrid should help (exact scientific terms).
  - MRR well below recall@10 → right doc found but ranked low → rerank should help.
- **Python note:** `with open(path, "w") as f:` is a context manager; the file is closed automatically, even on error. `"w"` overwrites. JSONL = one JSON object per line.

### 2. MRR (Mean Reciprocal Rank)
- Per query: find the **first** relevant doc in the ranked list and score `1 / its rank`. Rank 1 → 1.0, rank 2 → 0.5, rank 3 → 0.33, not in top 10 → 0.
- MRR = the average of that score over all queries.
- Example: 3 queries with the first hit at ranks 1, 3, and none → (1 + 0.33 + 0) / 3 = 0.44.
- It only cares about the first hit, so it fits "the user reads the top result" use cases. When several docs are relevant, use nDCG.
- Ours: dense MRR@10 = 0.662 → on average the first relevant doc sits around rank 1–2.
- Video: [MRR explained video](https://www.youtube.com/watch?v=Kt5odnswM7k)

### 3. Hybrid search (BM25 + RRF)
| | recall@5 | recall@10 | MRR@10 | nDCG@10 |
|---|---|---|---|---|
| dense | 0.760 | 0.845 | 0.662 | 0.703 |
| bm25 | 0.728 | 0.774 | 0.619 | 0.652 |
| hybrid (RRF) | 0.756 | 0.812 | 0.675 | 0.705 |

- Hybrid ≈ dense. BM25 is weaker, so fusing it pushes some good dense hits out of the top 10 (recall@10 drops). RRF helps most when both retrievers are similarly strong and miss different docs.
- Not every textbook improvement helps on every dataset; that's what the ablation shows.
- Possible tweaks: weight dense higher, fuse fewer candidates (20 instead of 100), stemming/stopwords in the BM25 tokenizer.

### 4. Rerank (cross-encoder)
| | recall@10 | MRR@10 | nDCG@10 | ms / query (p50) |
|---|---|---|---|---|
| dense | 0.845 | 0.662 | 0.703 | 16 |
| hybrid | 0.812 | 0.675 | 0.705 | 34 |
| dense + rerank | 0.842 | 0.683 | 0.716 | 1,295 |
| hybrid + rerank | **0.856** | **0.691** | **0.725** | 1,321 |

- A cross-encoder (`BAAI/bge-reranker-base`) reads the query and one doc together and outputs a relevance score. More accurate than embeddings, but it runs once per pair, so it only reorders the top 30 from a fast retriever.
- Hybrid alone wasn't worth it, but it helps together with rerank: it brings in docs dense missed, and the reranker fixes the order.
- Cost: ~80× slower (1.3 s vs 16 ms per query) for +0.022 nDCG. OK inside an agent that already spends seconds on the LLM; probably not for plain search.

### 5. Citations (`citation.py`)
- **Why:** better retrieval doesn't guarantee a better answer. The LLM can ignore the right doc or invent a source. Citations show which doc the answer used, and they can be checked in code, not by a weak judge.
- **Flow:** claim → hybrid + rerank → top 5 abstracts tagged `[doc:ID]` → LLM replies `VERDICT:` + `EXPLANATION:` with `[doc:ID]` after every sentence → regex parse → verify.
- **Labels:** BEIR qrels say what's relevant but not SUPPORT/CONTRADICT, so verdicts come from `allenai/scifact` (parquet revision, so no remote code runs). One row per (claim, evidence doc), merged per claim; empty label = NOT_ENOUGH_INFO.
- **Checks:**
  - **Fabricated:** cited an ID we didn't show → made up.
  - **Citation precision:** cited docs that are gold evidence ÷ all cited.
  - **Citation recall:** gold evidence docs that got cited ÷ all gold evidence. Both skipped for NOT_ENOUGH_INFO claims.
  - **Verdict accuracy**, overall and per gold label.
- **Setup:** 50 claims (fixed seed `Random(0)`), `llama3.2`, `temperature=0` for repeatable output. Retrieval and LLM time are measured separately.

## Terminology

### Tracing
- **Trace**: one run, question → answer (like one HTTP request).
- **Span**: one step inside a trace. Types: **GENERATION** (model call), **TOOL / RETRIEVER** (tool or search), **CHAIN** (internal step, usually skip it).
- **OpenTelemetry**: the open standard for traces and spans that Langfuse follows.
- **Callback**: code that **observes** every step (model, tool, retriever) without changing it. Langfuse's `CallbackHandler` is one.
- **Middleware**: code that **changes behavior** of the agent (e.g. `ModelCallLimitMiddleware`).
- **Flush**: send buffered traces to the server before the script exits (`get_client().flush()`).

### RAG data
- **Corpus**: all the text the retriever searches. Ours: 1 PDF (4 pages) → 9 chunks.
- **Chunk**: a piece of a document stored and retrieved as one unit (here 1000 chars, 200 overlap).
- **Embedding**: a vector that represents the meaning of a text; similar texts get close vectors.
- **Vector store**: a database of embeddings that finds the nearest ones to a query (Chroma).
  - **Dimensionality**: the length of each vector. `nomic-embed-text` → 768 numbers per text (and per query).
  - **Fixed per collection**: every vector must have the same size. Changing the embedding model means re-embedding the whole corpus.
  - **Capacity vs cost**: more dimensions = more room for meaning, but storage and search time grow with it (768 × float32 ≈ 3 KB per vector; SciFact's 5k docs ≈ 16 MB). Common sizes: 384, 768, 1536–3072. The model's training matters more than its size.
  - **Index**: Chroma uses HNSW (approximate nearest neighbours). In high dimensions distances get more similar to each other (curse of dimensionality); good embedding models are trained against that.
  - **Shrinking**: Matryoshka embeddings (nomic can be cut to 512/256/128 with a small quality loss) or quantization (int8/binary instead of float32). Matters at millions of docs, not at 5k.
- **k**: how many chunks the retriever returns (k=5).
- **Idempotent ingestion**: running ingestion again gives the same store, no duplicates (stable IDs + upsert).

### Evaluation
- **Eval**: a 0–1 score on a probabilistic output. A unit test is pass/fail.
- **Golden set**: a fixed list of questions with known answers and sources, used for every eval run.
- **Baseline**: the first measured score; every later change is compared to it.
- **recall@k**: share of the needed sources found in the top k results. Need {0,1}, got {0,2,3} → 0.5. Video: [recall@k explained video](https://www.youtube.com/watch?v=SmCzlHKiFfU)
- **Precision**: share of the returned results that are relevant. Recall = how many fish you caught; precision = how much of the net is fish.
- **must_contain (keywords)**: share of required words that appear in the answer.
- **LLM judge**: a model grades the answer against the expected answer (correct=1, partial=0.5, wrong=0).
- **MRR@10** (Mean Reciprocal Rank): 1 / rank of the first relevant result, averaged. Used by MS MARCO. Word by word:
  - **Mean**: the average over all queries.
  - **Reciprocal**: 1/x (the reciprocal of 2 is 1/2, of 5 is 1/5).
  - **Rank**: the position of the first relevant result in the list (1, 2, ...).
  - Together: per query take 1 / rank of the first correct result, then average. The higher the correct result sits (rank 1), the closer the score is to 1.
- **nDCG@10**: rank-weighted score; a hit at rank 1 counts more than at rank 10, normalized so 1.0 = perfect order. The main BEIR metric.
- **BEIR**: a public benchmark of retrieval datasets with relevance labels (SciFact is one).
- **Noise**: score variation between identical runs (~0.05 for our judge). A smaller change is not a real improvement.
- **Ablation**: add (or remove) one component at a time and measure each step, e.g. dense → hybrid → + rerank.
- **Regression check**: rerun an existing eval after a change to make sure the score didn't drop.

### Retrieval
- **Dense retrieval**: search by meaning. Each text → an embedding of 768 numbers (`nomic-embed-text`), all non-zero. No single number means anything; together they place the text as a point in space, and similar meanings are close points (cosine similarity). Finds "heart" ↔ "cardiology".
- **Sparse retrieval**: search by words. Each text → a vector with one slot per word in the vocabulary (tens of thousands), mostly zeros; each number is a (weighted) count of one word. Finds exact terms (gene/drug names).
- **BM25** ("Best Matching", formula version 25, Robertson et al., Okapi system, 1994): the standard sparse ranking. Scores docs by word overlap with the query; rare words count more than common ones ("gene" > "the"). Used in Elasticsearch. Code: `BM25Okapi` from `rank-bm25`.
- **Tokenize**: split text into words (here: lowercase + regex `\w+`).
- **Hybrid search**: combine dense and sparse results into one list.
- **RRF** (Reciprocal Rank Fusion): fuse ranked lists using only the rank. Each list gives a doc `1 / (60 + rank)`; sum and sort. Docs ranked high in both lists win.
  - **Why rank, not score**: dense scores (~0–1) and BM25 scores (~0–30) are on different scales and can't be added.
  - **Why 60**: flattens the gap between top ranks (1/61 vs 1/62), so agreement between lists matters more than one #1. From the original 2009 paper.
  - **vs score normalization** (min-max to 0–1, then add): keeps score gaps but is sensitive to outliers and needs tuning. RRF keeps only order: stable, almost no tuning, but loses "how confident" a retriever was.
