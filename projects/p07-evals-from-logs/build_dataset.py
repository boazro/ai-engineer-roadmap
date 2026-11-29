"""p07 part 4: freeze the clean traces into a versioned test set (datasets/vN.json).

Why "versioned": a score only means something if you know *which* test set produced it.
"Faithfulness 0.82 on v1" and "0.85 on v2" can't be compared; "0.82 -> 0.85 on v1" can.
So a version, once written, never changes. New logs -> a new version (v2, v3, ...).

Three things make that safe:
- the file is never overwritten: if datasets/v1.json exists, we stop
- every item has a stable id (a hash of its question), so the same question keeps the same id
  in v1 and v2 and you can follow it across versions
- the file holds a sha256 of its items: if anyone edits an item by hand, the hash no longer
  matches and the eval refuses to run (checked by load_dataset, used in later parts)

Unlike the raw logs (data/local/, git-ignored), the dataset is committed: it is cleaned and
redacted, and CI needs it.

    uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/build_dataset.py v1
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CLEAN_PATH = os.path.join(HERE, "..", "..", "data", "local", "p07", "clean_traces.jsonl")
DATASETS_DIR = os.path.join(HERE, "datasets")


def item_id(question: str) -> str:
    """Stable id: the same question always gets the same id (first 12 hex chars of its sha256)."""
    return hashlib.sha256(question.encode()).hexdigest()[:12]


def items_hash(items: list[dict]) -> str:
    """One fingerprint for all items. sort_keys: the same content always gives the same text."""
    text = json.dumps(items, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def to_item(row: dict) -> dict:
    """Only what a test needs. Latency, tags, level stay in the logs."""
    return {
        "id": item_id(row["question"]),
        "question": row["question"],
        # What the agent answered in production. Part 6 labels these by hand to test the judge.
        "answer_at_capture": row["answer"],
        "retrieved_doc_ids_at_capture": row["retrieved_doc_ids"],
        "source_trace_id": row["trace_id"],  # where it came from: open it in Langfuse
        "synthetic": "synthetic" in row["tags"],
    }


def load_dataset(version: str) -> dict:
    """Read datasets/<version>.json and check nobody changed it since it was built."""
    with open(os.path.join(DATASETS_DIR, f"{version}.json")) as f:
        dataset = json.load(f)
    if items_hash(dataset["items"]) != dataset["sha256"]:
        raise ValueError(f"{version}: items don't match sha256; the dataset was edited by hand")
    return dataset


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    out_path = os.path.join(DATASETS_DIR, f"{version}.json")
    if os.path.exists(out_path):
        sys.exit(f"{out_path} already exists. Versions never change: build a new one (e.g. v2).")

    with open(CLEAN_PATH) as f:
        items = [to_item(json.loads(line)) for line in f]
    items.sort(key=lambda it: it["id"])  # a fixed order, so the hash doesn't depend on log order

    dataset = {
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Langfuse traces, trace_name=chat, cleaned by clean_traces.py",
        "n_items": len(items),
        "sha256": items_hash(items),
        "items": items,
    }
    os.makedirs(DATASETS_DIR, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(dataset, f, indent=2, ensure_ascii=False)
    print(f"wrote {os.path.relpath(out_path)}: {len(items)} items, sha256 {dataset['sha256'][:12]}")

    load_dataset(version)  # read it back once: proves the hash check passes
    print("hash check ok")


if __name__ == "__main__":
    main()
