"""Retrieval metrics. ranked = what the retriever returned, in order; relevant = gold doc_ids.

In their own module so a client (eval_mcp.py) can score results without importing
eval_retrieval, which loads the whole retriever at import time.
"""

import math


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
