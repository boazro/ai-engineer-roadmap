"""Download SciFact (BEIR), build the retrieval golden set, and embed the corpus into Chroma.

Run once (re-running is safe: IDs are stable, so Chroma overwrites instead of duplicating):
    uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/load_scifact.py

Outputs:
    data/local/scifact/corpus.jsonl     one abstract per line (git-ignored, ~5k docs)
    scifact_golden.json                 test claims + the doc_ids that are relevant to each
    chroma_db/ collection "scifact"     one vector per abstract
"""

import json
import os
from typing import Any, cast

from datasets import Dataset, load_dataset
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "..", "data", "local", "scifact")
GOLDEN_PATH = os.path.join(HERE, "scifact_golden.json")
PERSIST_DIRECTORY = os.path.join(HERE, "chroma_db")
COLLECTION_NAME = "scifact"
EMBED_MODEL_NAME = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
BATCH_SIZE = 256  # docs per embedding call; small enough to show progress, big enough to be fast


def load_rows(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
    """load_dataset() can return several types; with split= it's a Dataset. to_list() gives
    plain dicts, which the type checker (and the reader) can follow."""
    return cast(Dataset, load_dataset(*args, **kwargs)).to_list()


def build_golden_set() -> list[dict]:
    """Join test qrels (claim_id -> relevant doc_ids) with the claim text."""
    queries = load_rows("BeIR/scifact", "queries", split="queries")
    qrels = load_rows("BeIR/scifact-qrels", split="test")

    claim_text = {str(q["_id"]): q["text"] for q in queries}
    relevant: dict[str, list[str]] = {}
    for row in qrels:
        if row["score"] > 0:  # BEIR qrels: score > 0 means relevant
            relevant.setdefault(str(row["query-id"]), []).append(str(row["corpus-id"]))

    return [
        {"id": qid, "question": claim_text[qid], "relevant_doc_ids": doc_ids}
        for qid, doc_ids in sorted(relevant.items(), key=lambda kv: int(kv[0]))
    ]


def load_corpus() -> list[Document]:
    """One Document per abstract. No chunking: abstracts are short (~200-300 words)."""
    corpus = load_rows("BeIR/scifact", "corpus", split="corpus")
    os.makedirs(DATA_DIR, exist_ok=True)
    docs = []
    with open(os.path.join(DATA_DIR, "corpus.jsonl"), "w") as f:
        for row in corpus:
            f.write(json.dumps(row) + "\n")
            docs.append(
                Document(
                    page_content=f"{row['title']}\n{row['text']}",
                    metadata={"doc_id": str(row["_id"]), "title": row["title"]},
                )
            )
    return docs


def main() -> None:
    golden = build_golden_set()
    with open(GOLDEN_PATH, "w") as f:
        json.dump(golden, f, indent=2)
    print(f"Golden set: {len(golden)} test claims -> {GOLDEN_PATH}")

    docs = load_corpus()
    print(f"Corpus: {len(docs)} abstracts")

    vectorstore = Chroma(
        embedding_function=OllamaEmbeddings(model=EMBED_MODEL_NAME),
        persist_directory=PERSIST_DIRECTORY,
        collection_name=COLLECTION_NAME,
    )
    # The SciFact doc_id is already unique and stable, so use it as the Chroma ID (same
    # idempotency idea as p01's hash IDs, without needing a hash).
    for start in range(0, len(docs), BATCH_SIZE):
        batch = docs[start : start + BATCH_SIZE]
        vectorstore.add_documents(batch, ids=[d.metadata["doc_id"] for d in batch])
        print(f"  embedded {start + len(batch)}/{len(docs)}")

    print(f"Chroma collection '{COLLECTION_NAME}': {vectorstore._collection.count()} vectors")  # pyright: ignore[reportPrivateUsage]


if __name__ == "__main__":
    main()
