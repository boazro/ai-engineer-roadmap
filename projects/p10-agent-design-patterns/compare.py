"""p10 part 4: run both versions on the same questions and compare."""

from pathlib import Path
from statistics import mean

import app_orchestrated
import llm_orchestrated
from questions import QUESTIONS, is_correct

ROUNDS = 3
RESULTS = Path(__file__).parent / "results" / "compare.md"


def summary(name: str, runs: list[dict]) -> str:
    calls = [r["llm_calls"] for r in runs]
    right = sum(r["right"] for r in runs)
    tokens = mean(r["tokens"] for r in runs)
    seconds = mean(r["seconds"] for r in runs)
    return (
        f"| {name} | {right}/{len(runs)} | {mean(calls):.1f} ({min(calls)}-{max(calls)}) "
        f"| {tokens:,.0f} | {seconds:.1f} s |"
    )


if __name__ == "__main__":
    agent = llm_orchestrated.build_agent()
    versions = {
        "LLM-orchestrated": lambda question: llm_orchestrated.ask(agent, question),
        "App-orchestrated": app_orchestrated.ask,
    }
    runs = {name: [] for name in versions}
    app_orchestrated.ask(QUESTIONS[0]["question"])  # warm-up: load the model first

    for _ in range(ROUNDS):
        for q in QUESTIONS:
            for name, ask in versions.items():
                out = ask(q["question"])
                out["right"] = is_correct(out["answer"], q["expect"])
                runs[name].append(out)
                mark = "✅" if out["right"] else "❌"
                print(f"{mark} {name}: {q['question']} ({out['llm_calls']} calls)")

    table = [
        "| Version | Right | LLM calls avg (min-max) | Tokens avg | Time avg |",
        "|---|---|---|---|---|",
        *(summary(name, runs[name]) for name in versions),
    ]
    RESULTS.write_text("\n".join(table) + "\n")
    print("\n" + "\n".join(table))
