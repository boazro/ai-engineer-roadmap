"""p07 part 6b: how often does the judge agree with the human? (judge calibration)

Two numbers:
- accuracy (raw agreement): the share of items where judge and human gave the same grade.
  Easy to read, but misleading: if 90% of answers fail and the judge says "fail" every time,
  accuracy is 0.90 and the judge is useless.
- Cohen's kappa: agreement *beyond what chance would give*. 1 = perfect, 0 = no better than
  guessing with the same pass rate, below 0 = worse than chance. Rough guide:
  < 0.4 weak, 0.4-0.6 moderate, 0.6-0.8 good, > 0.8 very good.

Plus the confusion matrix and the items where they disagree: those tell you how to fix the
rubric (part 6 -> fix -> run judge.py again -> run this again).

    uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/agreement.py v1
    ... agreement.py v1 claude   # compare with labels/claude_v1.json instead of human_v1.json
"""

import json
import os
import sys

from build_dataset import load_dataset

HERE = os.path.dirname(os.path.abspath(__file__))


def cohens_kappa(a: list[bool], b: list[bool]) -> float:
    """kappa = (observed agreement - chance agreement) / (1 - chance agreement)."""
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    # Chance agreement: both say pass by luck + both say fail by luck, given each one's pass rate.
    pa, pb = sum(a) / n, sum(b) / n
    chance = pa * pb + (1 - pa) * (1 - pb)
    if chance == 1:  # both always gave the same single grade: kappa is undefined
        return 1.0 if observed == 1 else 0.0
    return (observed - chance) / (1 - chance)


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    # Who made the reference labels: "human" (label.py) or "claude" (a stronger model, a
    # cheaper stand-in: it tells you how far the judge is from a better grader, not from a person).
    labeler = sys.argv[2] if len(sys.argv) > 2 else "human"
    dataset = load_dataset(version)
    with open(os.path.join(HERE, "results", f"judge_{version}.json")) as f:
        judge_run = json.load(f)
    with open(os.path.join(HERE, "labels", f"{labeler}_{version}.json")) as f:
        human = json.load(f)["labels"]  # "human" = the reference labels, whoever made them
    print(f"reference labels: {labeler}")

    # Both files must be about this exact dataset (part 4's hash), or the comparison is meaningless.
    if judge_run["dataset_sha256"] != dataset["sha256"]:
        sys.exit("judge results are for a different dataset; run judge.py again")

    judge_by_id = {r["id"]: r for r in judge_run["results"]}
    ids = [it["id"] for it in dataset["items"] if it["id"] in human]  # only labeled items
    if not ids:
        sys.exit("no human labels yet; run label.py first")
    h = [human[i]["pass"] for i in ids]
    j = [judge_by_id[i]["pass"] for i in ids]

    accuracy = sum(x == y for x, y in zip(h, j, strict=True)) / len(ids)
    kappa = cohens_kappa(h, j)
    print(f"{len(ids)} items labeled (of {dataset['n_items']}), judge = {judge_run['judge_model']}")
    print(f"human pass rate {sum(h) / len(h):.2f}   judge pass rate {sum(j) / len(j):.2f}")
    print(f"accuracy {accuracy:.2f}   Cohen's kappa {kappa:.2f}\n")

    # Confusion matrix: rows = human, columns = judge.
    both_pass = sum(x and y for x, y in zip(h, j, strict=True))
    both_fail = sum(not x and not y for x, y in zip(h, j, strict=True))
    judge_too_kind = sum(
        not x and y for x, y in zip(h, j, strict=True)
    )  # the dangerous one: bad answers pass
    judge_too_strict = sum(x and not y for x, y in zip(h, j, strict=True))
    print("                 judge PASS   judge FAIL")
    print(f"human PASS       {both_pass:10d}   {judge_too_strict:10d}")
    print(f"human FAIL       {judge_too_kind:10d}   {both_fail:10d}\n")

    questions = {it["id"]: it["question"] for it in dataset["items"]}
    print("Disagreements (fix the rubric from these):")
    for i in ids:
        if human[i]["pass"] != judge_by_id[i]["pass"]:
            side = "judge too kind  " if judge_by_id[i]["pass"] else "judge too strict"
            print(f"- {side} {questions[i][:50]!r}")
            print(f"    human: {human[i]['note'] or '-'}")
            print(f"    judge: {judge_by_id[i]['reason']}")


if __name__ == "__main__":
    main()
