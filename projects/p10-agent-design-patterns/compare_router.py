"""p10 topic 3, part 3: router vs sending every message to the SQL pipeline."""

from pathlib import Path
from statistics import mean

import app_orchestrated
import assistant
from questions import QUESTIONS, is_correct
from router import LABELLED, route

RESULTS = Path(__file__).parent / "results" / "router_compare.md"

# 6 DB questions with known answers + the 8 non-DB messages from part 1.
MESSAGES = [(q["question"], q["expect"]) for q in QUESTIONS]
MESSAGES += [(message, []) for message, label in LABELLED if label != "sql"]


def all_to_sql(message: str) -> dict:
    return {**app_orchestrated.ask(message), "route": "sql"}


if __name__ == "__main__":
    versions = {"Router": assistant.ask, "All to SQL": all_to_sql}
    route("hello")  # warm-up: load the model
    rows = []
    for name, ask in versions.items():
        runs = []
        for message, expect in MESSAGES:
            out = ask(message)
            runs.append(out | {"expect": expect})
            print(f"{name:10} [{out['route']:8}] {message} -> {out['answer'][:70]}")
        db = [r for r in runs if r["expect"]]
        other = [r for r in runs if not r["expect"]]
        right = sum(is_correct(r["answer"], r["expect"]) for r in db)
        forced = sum(r["route"] == "sql" for r in other)
        rows.append(
            f"| {name} | {right}/{len(db)} | {forced}/{len(other)} "
            f"| {mean(r['llm_calls'] for r in runs):.1f} "
            f"| {mean(r['tokens'] for r in runs):,.0f} "
            f"| {mean(r['seconds'] for r in runs):.1f} s |"
        )

    table = [
        "| Version | DB answers right | Non-DB sent to SQL | LLM calls | Tokens | Time |",
        "|---|---|---|---|---|---|",
        *rows,
    ]
    RESULTS.write_text("\n".join(table) + "\n")
    print("\n" + "\n".join(table))
