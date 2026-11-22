"""Score retrieval on SciFact: recall@5, recall@10, MRR@10, nDCG@10 for each retriever.

Retrieval only, no agent and no LLM judge, so it's fast and gives the same result every run.
Run load_scifact.py first.
    uv run --package p02-rag-hybrid python projects/p02-rag-hybrid/eval_retrieval.py
"""

import json
import math
import os
import re
import time
from collections.abc import Callable

import pandas as pd
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS_PATH = os.path.join(HERE, "..", "..", "data", "local", "scifact", "corpus.jsonl")
GOLDEN_PATH = os.path.join(HERE, "scifact_golden.json")
RESULTS_DIR = os.path.join(HERE, "results")
K = 10  # how many docs each retriever returns; every metric below is computed from this top-10

vectorstore = Chroma(
    embedding_function=OllamaEmbeddings(model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")),
    persist_directory=os.path.join(HERE, "chroma_db"),
    collection_name="scifact",
)


# ---------------------------------------------------------------- retrievers
# Each retriever takes a query and returns a ranked list of doc_ids (best first).
# Hybrid and rerank will be added here as new functions with the same signature.


def dense(query: str, k: int = K) -> list[str]:
    docs = vectorstore.similarity_search(query, k=k)
    return [d.metadata["doc_id"] for d in docs]


# BM25 = keyword search. It scores docs by exact word overlap with the query, giving more weight to
# rare words (a gene name counts more than "the"). The index lives in memory, built from the
# corpus.jsonl that load_scifact.py saved.
def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


t0 = time.perf_counter()
with open(CORPUS_PATH) as f:
    corpus = [json.loads(line) for line in f]
corpus_ids = [str(row["_id"]) for row in corpus]
bm25_index = BM25Okapi([tokenize(f"{row['title']} {row['text']}") for row in corpus])
print(f"Setup: BM25 index built in {time.perf_counter() - t0:.1f}s")


def bm25(query: str, k: int = K) -> list[str]:
    scores = bm25_index.get_scores(tokenize(query))
    top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
    return [corpus_ids[i] for i in top]


# Hybrid = Reciprocal Rank Fusion (RRF). Dense scores (cosine) and BM25 scores aren't on the same
# scale, so RRF ignores the scores and uses only the rank: each list gives a doc 1 / (60 + rank).
# A doc ranked high in both lists wins. 60 is the constant from the original RRF paper; it stops
# rank 1 from dominating everything else.
RRF_K = 60
CANDIDATES = 100  # take a deeper list from each retriever so the fusion has more to work with


def hybrid(query: str, k: int = K) -> list[str]:
    fused: dict[str, float] = {}
    for ranked in (dense(query, CANDIDATES), bm25(query, CANDIDATES)):
        for rank, doc_id in enumerate(ranked, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + 1 / (RRF_K + rank)
    return sorted(fused, key=lambda d: fused[d], reverse=True)[:k]


# Rerank = a cross-encoder reads the query and one doc *together* and outputs a relevance score.
# That's more accurate than embeddings (which encode query and doc separately), but much slower,
# so it only re-orders a short candidate list from a fast first-stage retriever.
RERANK_CANDIDATES = 30
t0 = time.perf_counter()
reranker = CrossEncoder("BAAI/bge-reranker-base")
print(f"Setup: reranker loaded in {time.perf_counter() - t0:.1f}s (device: {reranker.device})")
doc_text = {str(row["_id"]): f"{row['title']}\n{row['text']}" for row in corpus}


def rerank(query: str, candidates: list[str]) -> list[str]:
    scores = reranker.predict([(query, doc_text[d]) for d in candidates])
    ranked = sorted(zip(candidates, scores, strict=True), key=lambda pair: pair[1], reverse=True)
    return [doc_id for doc_id, _ in ranked[:K]]


def dense_rerank(query: str) -> list[str]:
    return rerank(query, dense(query, RERANK_CANDIDATES))


def hybrid_rerank(query: str) -> list[str]:
    return rerank(query, hybrid(query, RERANK_CANDIDATES))


RETRIEVERS: dict[str, Callable[[str], list[str]]] = {
    "dense": dense,
    "bm25": bm25,
    "hybrid": hybrid,
    "dense+rerank": dense_rerank,
    "hybrid+rerank": hybrid_rerank,
}


# ---------------------------------------------------------------- metrics
# ranked = what the retriever returned, in order. relevant = the gold doc_ids from qrels.


def recall_at(ranked: list[str], relevant: set[str], k: int) -> float:
    """Fraction of the relevant docs that appear in the top k."""
    return len(set(ranked[:k]) & relevant) / len(relevant)


def mrr(ranked: list[str], relevant: set[str]) -> float:
    """1 / rank of the first relevant doc (1.0 if it's first, 0.5 if second, 0 if missing)."""
    for rank, doc_id in enumerate(ranked, start=1):
        if doc_id in relevant:
            return 1 / rank
    return 0.0


def ndcg_at(ranked: list[str], relevant: set[str], k: int) -> float:
    """Discounted gain: a hit at rank r is worth 1/log2(r+1), normalised by the best order."""
    dcg = sum(
        1 / math.log2(rank + 1) for rank, d in enumerate(ranked[:k], start=1) if d in relevant
    )
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal


# ---------------------------------------------------------------- run


def main() -> None:
    with open(GOLDEN_PATH) as f:
        golden = json.load(f)
    rows = []
    for name, retrieve in RETRIEVERS.items():
        for q in golden:
            start = time.perf_counter()
            ranked = retrieve(q["question"])
            ms = (time.perf_counter() - start) * 1000  # wall-clock time for this one query
            relevant = set(q["relevant_doc_ids"])
            rows.append(
                {
                    "retriever": name,
                    "id": q["id"],
                    "recall@5": recall_at(ranked, relevant, 5),
                    "recall@10": recall_at(ranked, relevant, 10),
                    "MRR@10": mrr(ranked, relevant),
                    "nDCG@10": ndcg_at(ranked, relevant, 10),
                    "ms": ms,
                }
            )
        print(f"{name}: {len(golden)} claims scored")

    df = pd.DataFrame(rows)
    table = df.groupby("retriever", sort=False)[
        ["recall@5", "recall@10", "MRR@10", "nDCG@10"]
    ].mean()
    # Latency: median is the typical query, p95 is the slow tail (1 in 20 queries is slower).
    latency = df.groupby("retriever", sort=False)["ms"]
    table["ms p50"] = latency.median()
    table["ms p95"] = latency.quantile(0.95)
    table["total s"] = latency.sum() / 1000
    print(table.round(3))

    os.makedirs(RESULTS_DIR, exist_ok=True)
    df.to_json(os.path.join(RESULTS_DIR, "scifact_retrieval.json"), orient="records", indent=2)
    table.round(4).to_json(
        os.path.join(RESULTS_DIR, "scifact_summary.json"), orient="index", indent=2
    )


if __name__ == "__main__":
    main()
