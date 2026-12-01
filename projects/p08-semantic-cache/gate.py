"""p07 part 7: the regression gate. Runs the agent on the test set, grades it, and fails
(exit code 1) if it got worse than the saved baseline. CI runs this on every pull request.

Steps:
1. ask the *current* agent every question in datasets/<version>.json (fresh answers: we test
   the code as it is now, not the answers captured in the logs)
2. grade each answer with judge.py (judge v2, kappa 0.66 against the reference labels)
3. compare with baselines/<version>.json:
   - FAIL if the pass rate dropped more than TOLERANCE
   - list every item that went pass -> fail (stable ids from part 4 make this possible)

Only compare like with like: the baseline must be for the same dataset (sha256) and the same
judge version. Otherwise the numbers measure different things, and the gate refuses to run.

Eval runs are tagged "p08-eval" in Langfuse, not "p08-cli": export_traces.py must never pick up
our own test questions as "production traffic" (the test set would start testing itself).

    uv run --package p08-semantic-cache python projects/p08-semantic-cache/gate.py v1
    ... gate.py v1 --update-baseline   # after a change you accept: save this run as the baseline
"""

import asyncio
import contextlib
import json
import os
import sys

from build_dataset import load_dataset
from judge import JUDGE_MODEL, judge, load_corpus
from langfuse import get_client
from mcp import Client
from mcp_tools import load_tools
from rag_agent_v8 import MCP_SERVER, build_agent, run_config

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINES_DIR = os.path.join(HERE, "baselines")
JUDGE_VERSION = 2

# How much the pass rate may drop before we call it a regression. The agent and the judge are
# LLMs: two runs of the same code don't give exactly the same score (noise). With 27 items one
# item = 0.037, so 0.05 allows one item to flip by chance. Measure the noise (run twice) before
# you pick this number; a gate that fails at random gets switched off.
TOLERANCE = 0.05


def answer_and_docs(messages: list) -> tuple[str, list[str]]:
    """The final answer and the doc_ids search_papers returned (like clean_traces.parse)."""
    answer = messages[-1].content
    doc_ids = []
    for m in messages:
        if m.type == "tool" and m.name == "search_papers":
            with contextlib.suppress(json.JSONDecodeError, KeyError, TypeError):
                doc_ids += [str(p["doc_id"]) for p in json.loads(m.content)["papers"]]
    return answer, doc_ids


async def run_agent(questions: list[str]) -> list[tuple[str, list[str]]]:
    async with Client(MCP_SERVER) as client:
        agent = build_agent(await load_tools(client))  # stateless, like make_traffic.py
        outputs = []
        for i, question in enumerate(questions, 1):
            config = run_config()
            # never "production traffic" (export_traces.py keeps only p06/p07/p08 cli/api tags)
            config.setdefault("metadata", {})["langfuse_tags"] = ["p08-eval"]
            try:
                result = await agent.ainvoke(
                    {"messages": [{"role": "user", "content": question}]}, config=config
                )
                outputs.append(answer_and_docs(result["messages"]))
            except Exception as e:  # a crash is a failed item, not a crashed gate
                outputs.append((f"ERROR: {e}", []))
            print(f"  agent {i}/{len(questions)}", end="\r", flush=True)
    get_client().flush()
    print()
    return outputs


def main():
    version = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "v1"
    update = "--update-baseline" in sys.argv
    dataset = load_dataset(version)  # refuses a hand-edited dataset
    baseline_path = os.path.join(BASELINES_DIR, f"{version}.json")

    # 1. fresh answers from the current agent
    items = dataset["items"]
    print(f"running the agent on {len(items)} items of {version} ...")
    outputs = asyncio.run(run_agent([it["question"] for it in items]))

    # 2. grade them
    corpus = load_corpus()
    results = {}
    for item, (answer, docs) in zip(items, outputs, strict=True):
        grade = judge(item["question"], answer, docs, corpus)
        results[item["id"]] = {"pass": grade["pass"], "reason": grade["reason"], "answer": answer}
    pass_rate = sum(r["pass"] for r in results.values()) / len(results)
    print(f"pass rate {pass_rate:.3f} ({sum(r['pass'] for r in results.values())}/{len(results)})")

    run = {
        "dataset": version,
        "dataset_sha256": dataset["sha256"],
        "judge_model": JUDGE_MODEL,
        "judge_version": JUDGE_VERSION,
        "pass_rate": pass_rate,
        "results": results,
    }
    os.makedirs(BASELINES_DIR, exist_ok=True)
    with open(os.path.join(HERE, "results", f"gate_{version}_last_run.json"), "w") as f:
        json.dump(run, f, indent=2)  # for debugging a failed gate: every answer and reason

    if update:
        with open(baseline_path, "w") as f:
            json.dump(run, f, indent=2)
        print(f"baseline saved: {os.path.relpath(baseline_path)}")
        return

    # 3. compare with the baseline
    if not os.path.exists(baseline_path):
        sys.exit("no baseline yet: run with --update-baseline first")
    with open(baseline_path) as f:
        baseline = json.load(f)
    for key in ("dataset_sha256", "judge_model", "judge_version"):
        if baseline[key] != run[key]:
            sys.exit(f"baseline has a different {key}: not comparable. Make a new baseline.")

    regressions = [
        i for i in results if baseline["results"].get(i, {}).get("pass") and not results[i]["pass"]
    ]
    fixes = [
        i
        for i in results
        if not baseline["results"].get(i, {}).get("pass", True) and results[i]["pass"]
    ]
    questions = {it["id"]: it["question"] for it in items}
    print(
        f"baseline {baseline['pass_rate']:.3f} -> now {pass_rate:.3f} "
        f"(allowed drop {TOLERANCE}); {len(regressions)} pass->fail, {len(fixes)} fail->pass"
    )
    for i in regressions:
        print(f"  REGRESSED {questions[i][:60]!r}: {results[i]['reason'][:80]}")

    if pass_rate < baseline["pass_rate"] - TOLERANCE:
        print("GATE: FAIL")
        sys.exit(1)  # exit code 1 = CI marks the check red and blocks the merge
    print("GATE: PASS")


if __name__ == "__main__":
    main()
