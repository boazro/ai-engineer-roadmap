# Project 2: RAG with hybrid search, reranking, and citations

**Goal:** Improve Project 1's numbers with hybrid search, reranking, and verified citations, measuring each step (ablation).

**Builds on:** p01

**Done when:** an ablation table, e.g. dense → hybrid → + rerank.

## TL;DR

**Use hybrid + rerank in the agent.** On SciFact it is the best retriever (nDCG@10 0.703 → 0.725), and the agent passes the p01 regression check (judge 0.90 → 0.96). The gain is real but small, and reranking makes retrieval ~80× slower (16 ms → 1.3 s), which is acceptable only because the LLM call already takes 6–50 s. Hybrid without rerank isn't worth it. Citations are grounded (0% fabricated) but imprecise (precision 0.29), and verdicts are weak (0.58 with llama3.2): **retrieval is no longer the bottleneck; the LLM is.**

## Summary

p02 replaced plain dense retrieval with **hybrid search (BM25 + dense, fused with RRF) plus a cross-encoder reranker**, measured each step on a real retrieval benchmark, added verifiable citations, and confirmed the agent didn't get worse.

| Question | Answer |
|---|---|
| Does hybrid help? | Alone, barely: nDCG@10 0.703 → 0.705 on SciFact, and recall@10 drops. |
| Does rerank help? | Yes: nDCG@10 0.716 on dense, **0.725 on hybrid** (best), MRR 0.662 → 0.691. |
| What does it cost? | Retrieval goes from 16 ms to ~1.3 s per query (~80×). Small next to an LLM call (6–50 s). |
| Can the model cite reliably? | It never invents a source (0% fabricated) and cites the gold evidence 78% of the time, but over-cites (precision 0.29). Verdict accuracy with llama3.2 is only 0.58. |
| Did the agent regress? | No. p01 golden set with qwen3:8b: judge 0.90 → **0.96**, must_contain 0.91 → 0.95. |

Key lessons:

- **Measure on a corpus where retrieval can fail.** p01's 9-chunk PDF gave recall@5 = 1.00 for anything, so SciFact (5,183 abstracts, 300 labeled claims) is the retrieval benchmark from now on, and the p01 golden set is the end-to-end regression check.
- **A retrieval-only eval is cheap and deterministic.** No LLM, no judge noise, so even small gaps are real. The end-to-end judge has ~±0.05 noise.
- **Components interact.** Hybrid wasn't worth it alone but was the best base for the reranker.
- **Always report latency next to quality.** +0.022 nDCG for 80× retrieval time is a choice, not an automatic win.
- **The LLM, not retrieval, is now the weak link** (verdicts, over-citing).

Files:

| File | What it does |
|---|---|
| `load_scifact.py` | Downloads SciFact, writes `scifact_golden.json`, embeds the corpus into Chroma (run once). |
| `eval_retrieval.py` | Ablation: dense, bm25, hybrid, dense+rerank, hybrid+rerank. Metrics + latency. |
| `citation.py` | Verdict + `[doc:ID]` citations on 50 SciFact claims, verified in code. |
| `rag_agent_v2.py` | The p01 agent with hybrid + rerank retrieval over the PDF. |
| `eval.py`, `golden_set.json` | p01's end-to-end eval, used as the regression check. |

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p01-observability-baseline/rag_agent_v1.py projects/p02-rag-hybrid/rag_agent_v2.py
```

## Run

```bash
uv run --package p02-rag-hybrid python projects/p02-rag-hybrid/rag_agent_v2.py
```

## Results

### Setup

| | |
|---|---|
| Dataset | SciFact (BEIR) test set: 300 claims, 5,183 abstracts, one vector per abstract (no chunking) |
| Labels | BEIR qrels: the relevant `doc_id`s for each claim |
| Dense | `nomic-embed-text` (Ollama), Chroma cosine similarity |
| BM25 | `rank-bm25` `BM25Okapi`, lowercase `\w+` tokens, no stemming or stopwords |
| Hybrid | Reciprocal Rank Fusion, k=60, over the top 100 from dense and from BM25 |
| Rerank | `BAAI/bge-reranker-base` cross-encoder on Apple MPS, over the top 30 candidates |
| Machine | MacBook (Apple Silicon); Ollama and the reranker run locally |

Reproduce:

```bash
uv run --package p02-rag-hybrid python projects/p02-rag-hybrid/load_scifact.py      # once, ~few min
uv run --package p02-rag-hybrid python projects/p02-rag-hybrid/eval_retrieval.py   # ~13 min
```

Outputs: `results/scifact_summary.json` (the table below) and `results/scifact_retrieval.json` (one row per claim and retriever, with timing).

### Ablation

| Retriever | recall@5 | recall@10 | MRR@10 | nDCG@10 | ms / query (p50) | ms / query (p95) | 300 claims |
|---|---|---|---|---|---|---|---|
| dense | 0.760 | 0.845 | 0.662 | 0.703 | 16 | 20 | 5 s |
| bm25 | 0.728 | 0.774 | 0.619 | 0.652 | 12 | 23 | 4 s |
| hybrid (RRF) | 0.756 | 0.812 | 0.675 | 0.705 | 34 | 48 | 11 s |
| dense + rerank | 0.780 | 0.842 | 0.683 | 0.716 | 1,295 | 1,322 | 6.5 min |
| hybrid + rerank | 0.775 | **0.856** | **0.691** | **0.725** | 1,321 | 1,346 | 6.6 min |

One-time setup cost (not in the table): embedding the corpus a few minutes (once, persisted in Chroma), building the BM25 index 0.5 s, loading the reranker 3 s.

### What the numbers say

- **Dense is a strong baseline.** nomic-embed-text already finds a relevant abstract in the top 10 for most claims (recall@10 0.845).
- **BM25 alone is weaker** (nDCG 0.652). SciFact claims paraphrase the abstracts, so exact word overlap misses many matches.
- **Hybrid alone barely helps** (nDCG 0.703 → 0.705) and loses recall@10 (0.845 → 0.812): the weaker BM25 list pushes good dense hits out of the top 10. It roughly doubles latency, but at 34 ms that's still cheap.
- **Rerank improves ranking** on both bases (MRR and nDCG up), so the right abstract moves closer to rank 1.
- **Hybrid + rerank is best on every ranking metric** (nDCG +0.022, MRR +0.029 over dense). Hybrid feeds the reranker a few relevant docs that dense alone missed; the reranker fixes the order. Hybrid is worth it only together with rerank.
- **Rerank is ~80× slower** (~1.3 s per query vs 16 ms). 30 cross-encoder passes per query dominate; first-stage retrieval is noise next to it.
- The eval is deterministic, so the gaps are real, but they're small.

### Trade-off

| Choice | When |
|---|---|
| dense | Default. Fast, nearly as good. |
| hybrid + rerank | When answer quality matters more than ~1.3 s extra per question (e.g. an agent that already spends seconds on the LLM call). |
| Cheaper rerank | Fewer candidates (e.g. 10 instead of 30) or a smaller model (`ms-marco-MiniLM-L-6-v2`). Not measured yet. |

## Citations

`citation.py` answers 50 SciFact claims (fixed seed) with `llama3.2`, temperature 0. Each claim gets the top 5 abstracts from hybrid + rerank, tagged `[doc:ID]`. The model gives a verdict (SUPPORT / CONTRADICT / NOT_ENOUGH_INFO) and must end every sentence with a `[doc:ID]`. The code then checks the citations:

- **Fabricated:** cited an ID that wasn't in the 5 abstracts shown.
- **Precision / recall:** cited IDs vs. SciFact's gold evidence docs (`allenai/scifact`, loaded from the parquet revision so no remote code runs). Only claims that have evidence count.

```bash
uv run --package p02-rag-hybrid python projects/p02-rag-hybrid/citation.py   # ~7 min
```

Outputs: `results/citations_summary.json` and `results/citations.json` (one row per claim, with the full reply).

| Metric | Value |
|---|---|
| Verdict accuracy | 0.58 (SUPPORT 0.67, NEI 0.55, CONTRADICT 0.44) |
| Unparseable replies | 0.00 |
| Replies with at least 1 citation | 0.94 |
| Fabricated citation rate | 0.00 |
| Citation precision | 0.29 |
| Citation recall | 0.78 |
| Retrieval, s per claim (p50) | 1.4 |
| LLM, s per claim (p50) | 6.5 |

What the numbers say:

- **Citations are grounded, not precise.** The model never invented an ID and cited the gold evidence 78% of the time, but it cites 3–5 abstracts when the evidence is usually 1. Most of its citations are "related" rather than "the proof".
- **The verdict is the weak part.** 58% on a 3-way choice. CONTRADICT is hardest (0.44), and 6 of 20 NEI claims were called CONTRADICT. A 3B model struggles to tell "contradicts" from "doesn't address".
- **Retrieval isn't the bottleneck.** The LLM takes ~6.5 s per claim; reranking adds 1.4 s, about 20% of the total. This supports using hybrid + rerank in an agent.
- 50 claims is small: one claim is 2 points of accuracy.

Ideas not tried yet: cite only the abstract that decides the verdict (raises precision), a larger model for the verdict, and checking that the cited abstract actually contains the claim's key terms.

## Regression check

The agent (`rag_agent_v2.py`) now retrieves with hybrid + rerank over the PDF chunks: dense and BM25 top 20 each, RRF, cross-encoder keeps the top 5. The retriever is wrapped in `RunnableLambda`, so the tool and `eval.py` didn't change. Everything else (prompt, chunking, model, judge) matches p01's qwen3:8b run.

```bash
cd projects/p02-rag-hybrid && OLLAMA_MODEL=qwen3:8b uv run --package p02-rag-hybrid python eval.py   # ~21 min
```

Full rows in `results/regression_qwen3.json`, compared with p01's `results/qwen3.json`:

| Metric | p01 (dense) | p02 (hybrid + rerank) |
|---|---|---|
| judge, fact (17) | 0.97 | **1.00** |
| judge, multi_hop (5) | 0.80 | **1.00** |
| judge, unanswerable (3) | 0.67 | 0.67 |
| **judge, All (25)** | **0.90** | **0.96** |
| must_contain, all | 0.91 | 0.95 |
| recall@5 | 1.00 | 1.00 |

**Passes the bar** (judge ≥ 0.90). Only two questions changed, both up:

- q19 (multi_hop, 0 → 1): now finds that the Valkyrie-H9 is the sub-zero model and gives its 55-minute charge time.
- q16 (fact, 0.5 → 1): correct both times. p01 noted the judge marked it PARTIAL by mistake.

Read this as "no regression", not "+0.06 better": the judge's noise is about ±0.05, and with 9 chunks recall@5 can't move. The real retrieval gains are the SciFact numbers above.
