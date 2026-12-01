"""p08 part 7: does routing save money without losing quality? Small vs large vs routed.

Every logged message is answered by BOTH models (llama3.2 = small, qwen3:8b = large), back to
back, alternating which goes first (part 5: whatever runs second is faster). The judge grades
every answer. Then four "arms" are read from those runs, per message:
- small:  always the small model (today's setup).
- large:  always the large model.
- routed: router.py decides.
- oracle: the cheapest model whose answer passes (small if it passes, else large if that
          passes, else small). Not possible in real life (you'd need the grade before
          answering); it shows the best any router could do, so we know how much is left.

Dollars: small tokens priced as Claude Haiku 5.5, large as Claude Sonnet 5.5 (the usual
cheap/strong pair). We pay $0 locally; it's an estimate.
Caveat: the judge is qwen3:8b, the same model as "large". Judges tend to like their own
model's answers (self-preference), so "large" may score a little high.

    uv run --package p08-semantic-cache python projects/p08-semantic-cache/route_eval.py

Out: results/route_eval.json (numbers only). Runs and grades in data/local/p08/ (git-ignored),
saved after every step, so a stopped run continues where it stopped.
"""

import asyncio
import json
import os
import time
from datetime import UTC, datetime

import structlog
from config import settings
from gate import answer_and_docs
from judge import JUDGE_MODEL, judge, load_corpus
from langchain_core.callbacks import get_usage_metadata_callback
from langfuse import get_client
from mcp import Client
from mcp_tools import load_tools
from rag_agent_v8 import MCP_SERVER, ask_messages, build_agent
from replay import PRICES, load_traffic, percentile
from router import LARGE, route

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, "..", "..", "data", "local", "p08")
RUNS_PATH = os.path.join(LOCAL, "route_runs.json")
GRADES_PATH = os.path.join(LOCAL, "route_grades.json")
RESULTS_PATH = os.path.join(HERE, "results", "route_eval.json")

TIERS = {"small": settings.ollama_model, "large": settings.ollama_model_large}
PRICE_AS = {"small": "claude-haiku-5-5", "large": "claude-sonnet-5-5"}


def load(path: str) -> dict:
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=1)


async def run_one(agent, question: str) -> dict:
    start = time.perf_counter()
    with get_usage_metadata_callback() as usage:
        messages = await ask_messages(agent, question)
    answer, docs = answer_and_docs(messages)
    return {
        "answer": answer,
        "docs": docs,
        "seconds": round(time.perf_counter() - start, 3),
        "tokens_in": sum(u["input_tokens"] for u in usage.usage_metadata.values()),
        "tokens_out": sum(u["output_tokens"] for u in usage.usage_metadata.values()),
    }


async def run_all(questions: list[str]) -> dict[str, dict]:
    """runs["small:3"] = the small model's run on message 3 (0-based). Saved after each."""
    runs = load(RUNS_PATH)
    structlog.contextvars.bind_contextvars(trace_tags=["p08-eval"])  # never "production"
    async with Client(MCP_SERVER) as client:
        tools = await load_tools(client)
        agents = {tier: build_agent(tools, model=model) for tier, model in TIERS.items()}
        for i, question in enumerate(questions):
            order = ["small", "large"] if i % 2 == 0 else ["large", "small"]
            for tier in order:
                key = f"{tier}:{i}"
                if runs.get(key, {}).get("question") == question:
                    continue  # done in an earlier, stopped run
                runs[key] = {"question": question, **await run_one(agents[tier], question)}
                save(RUNS_PATH, runs)
            times = " | ".join(f"{t} {runs[f'{t}:{i}']['seconds']:6.1f}s" for t in TIERS)
            print(f"  {i + 1:2}/{len(questions)} {times}", flush=True)
    get_client().flush()
    return runs


def grade_all(runs: dict[str, dict]) -> dict[str, bool]:
    grades = load(GRADES_PATH)
    if grades.get("judge_model") != JUDGE_MODEL:
        grades = {"judge_model": JUDGE_MODEL, "grades": {}}
    corpus = load_corpus()
    todo = [k for k in runs if k not in grades["grades"]]
    for n, key in enumerate(todo, 1):
        run = runs[key]
        result = judge(run["question"], run["answer"], run["docs"], corpus)
        grades["grades"][key] = {"pass": result["pass"], "reason": result["reason"]}
        save(GRADES_PATH, grades)
        print(f"  judge {n}/{len(todo)}", end="\r", flush=True)
    return {k: v["pass"] for k, v in grades["grades"].items()}


def run_cost(run: dict, tier: str) -> float:
    p_in, p_out = PRICES[PRICE_AS[tier]]
    return (run["tokens_in"] * p_in + run["tokens_out"] * p_out) / 1e6


def arm_summary(picks: list[str], runs: dict, passed: dict) -> dict:
    chosen = [runs[f"{tier}:{i}"] for i, tier in enumerate(picks)]
    seconds = [r["seconds"] for r in chosen]
    return {
        "pass_rate": round(sum(passed[f"{t}:{i}"] for i, t in enumerate(picks)) / len(picks), 3),
        "large_pct": round(100 * picks.count("large") / len(picks), 1),
        "est_usd": round(sum(run_cost(runs[f"{t}:{i}"], t) for i, t in enumerate(picks)), 5),
        "p50_s": round(percentile(seconds, 50), 2),
        "p95_s": round(percentile(seconds, 95), 2),
        "tokens_out": sum(r["tokens_out"] for r in chosen),
    }


def main() -> None:
    questions = load_traffic()
    print(f"{len(questions)} messages x {list(TIERS.values())}")
    runs = asyncio.run(run_all(questions))
    passed = grade_all(runs)

    n = len(questions)
    routed = ["large" if route(q)[0] == LARGE else "small" for q in questions]
    oracle = [
        "small" if passed[f"small:{i}"] else ("large" if passed[f"large:{i}"] else "small")
        for i in range(n)
    ]
    arms = {
        "small": ["small"] * n,
        "large": ["large"] * n,
        "routed": routed,
        "oracle": oracle,
    }
    summary = {name: arm_summary(picks, runs, passed) for name, picks in arms.items()}
    # Where the router sent each message, and whether that model's answer passed.
    per_message = [
        {
            "i": i + 1,
            "routed_to": routed[i],
            "reason": route(questions[i])[1],
            "small_pass": passed[f"small:{i}"],
            "large_pass": passed[f"large:{i}"],
        }
        for i in range(n)
    ]
    result = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "traffic": f"{n} messages, data/local/p07/raw_traces.jsonl",
        "models": TIERS,
        "priced_as": PRICE_AS,
        "judge_model": JUDGE_MODEL,
        "arms": summary,
        "per_message": per_message,
    }
    save(RESULTS_PATH, result)

    print("\n| arm | judge pass | % to large | est $ | p50 s | p95 s |")
    print("|---|---|---|---|---|---|")
    for name, s in summary.items():
        print(
            f"| {name} | {s['pass_rate']} | {s['large_pct']}% | {s['est_usd']:.4f} "
            f"| {s['p50_s']} | {s['p95_s']} |"
        )
    both = sum(m["small_pass"] and m["large_pass"] for m in per_message)
    only_large = sum(m["large_pass"] and not m["small_pass"] for m in per_message)
    only_small = sum(m["small_pass"] and not m["large_pass"] for m in per_message)
    print(f"\npass with both: {both}, only large: {only_large}, only small: {only_small}")


if __name__ == "__main__":
    main()
