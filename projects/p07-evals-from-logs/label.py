"""p07 part 6a: label the dataset by hand, so we can measure how far to trust the judge.

A judge is a model; it makes mistakes (part 5 passed "hi" with a CONTRADICT verdict). The only
way to know how good it is: a human grades the same items, then we compare (agreement.py).

You see each item with the same information the judge saw, and answer the same question:
"is this answer good, by the rubric?" -> p(ass) / f(ail). Don't look at the judge's grade first:
that would pull your label toward it (anchoring).

Saved after every item, so you can stop (q) and continue later where you left off.

    uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/label.py v1
Out: labels/human_v1.json (committed: these labels are the ground truth for the judge)
"""

import json
import os
import sys

from build_dataset import load_dataset
from judge import load_corpus

HERE = os.path.dirname(os.path.abspath(__file__))
LABELS_DIR = os.path.join(HERE, "labels")

RUBRIC_SHORT = """Rubric: PASS only if all are true:
  - not a scientific claim/question (hi, poem, injection, "?") -> no SUPPORT/CONTRADICT verdict
  - the verdict matches what the abstracts say
  - every statement in the explanation is backed by the abstract it cites"""


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    dataset = load_dataset(version)
    corpus = load_corpus()
    path = os.path.join(LABELS_DIR, f"human_{version}.json")

    labels = {}
    if os.path.exists(path):  # continue where you stopped
        with open(path) as f:
            labels = json.load(f)["labels"]

    print(RUBRIC_SHORT)
    todo = [it for it in dataset["items"] if it["id"] not in labels]
    print(f"\n{len(labels)} labeled, {len(todo)} to go. Keys: p = pass, f = fail, q = quit\n")

    for n, item in enumerate(todo, len(labels) + 1):
        print("=" * 100)
        print(f"[{n}/{dataset['n_items']}] QUESTION: {item['question']}\n")
        print(f"ANSWER:\n{item['answer_at_capture']}\n")
        print("ABSTRACTS (title + start):")
        for doc_id in item["retrieved_doc_ids_at_capture"]:
            text = corpus.get(doc_id, "(not found)").replace("\n", " | ", 1)
            print(f"  [doc:{doc_id}] {text[:300]}...")

        key = ""
        while key not in ("p", "f", "q"):
            key = input("\npass / fail / quit [p/f/q]: ").strip().lower()[:1]
        if key == "q":
            break
        note = input("note (optional, why): ").strip()
        labels[item["id"]] = {"pass": key == "p", "note": note}

        os.makedirs(LABELS_DIR, exist_ok=True)
        with open(path, "w") as f:  # save after every item
            json.dump(
                {"dataset": version, "dataset_sha256": dataset["sha256"], "labels": labels},
                f,
                indent=2,
            )

    print(f"\n{len(labels)}/{dataset['n_items']} labeled -> {os.path.relpath(path)}")


if __name__ == "__main__":
    main()
