"""p08 part 6: savings vs quality at several cache thresholds, graded with p07's judge.

A looser threshold (larger distance) gives more hits, so more savings, but also more wrong
answers served from the cache. This measures both at each threshold, so the choice is a number,
not a guess.

How (cheap on purpose):
1. Run the agent ONCE on every logged message (temperature 0: the same question gives the same
   answer, so re-running per threshold would only cost time). Keep the answer, the papers it
   retrieved, its tokens, and whether part 4's rules let it be cached.
2. Simulate the cache at each threshold, offline, with the same embeddings (nomic-embed-text)
   and the same rules as ask_cached(): in arrival order, a message is a hit when its nearest
   stored message is within the threshold; a miss runs the agent and is stored if allowed.
   check_simulation() compares this with the real Redis replay (part 5) at 0.1.
3. Quality, two ways:
   - judge: p07's judge v2 grades the answer the user would get (for a hit: the cached answer,
     with the papers it was based on). Drop = pass rate with cache - pass rate without.
   - verdict flips: a hit whose VERDICT differs from what the agent says for this exact
     question. No judge needed, so it can't be fooled by a kind judge.
4. Probes (probes/v1.json): hand-written pairs with known answers. Each base claim is cached;
   a hit for its paraphrase is right, a hit for its opposite or for another subject is a
   false hit by construction.

    uv run --package p08-semantic-cache python projects/p08-semantic-cache/sweep.py

Out: results/sweep.json (numbers only, committed). Per-message runs and judge grades are kept
in data/local/p08/ (git-ignored: the logs hold personal data) and reused on the next run.
"""

import asyncio
import json
import os
from datetime import UTC, datetime

import numpy as np
import structlog
from config import settings
from gate import answer_and_docs
from judge import JUDGE_MODEL, judge, load_corpus, verdicts
from langchain_core.callbacks import get_usage_metadata_callback
from langfuse import get_client
from mcp import Client
from mcp_tools import load_tools
from rag_agent_v8 import MCP_SERVER, ask_messages, build_agent
from redisvl.utils.vectorize import OllamaTextVectorizer
from replay import PRICES, load_traffic
from semantic_cache import turn_messages, why_bypass, why_not_store

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, "..", "..", "data", "local", "p08")
RUNS_PATH = os.path.join(LOCAL, "sweep_agent_runs.json")
GRADES_PATH = os.path.join(LOCAL, "sweep_judge_grades.json")
PROBES_PATH = os.path.join(HERE, "probes", "v1.json")
RESULTS_PATH = os.path.join(HERE, "results", "sweep.json")

THRESHOLDS = [0.0, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3]
PRICE_MODEL = "claude-sonnet-5-5"  # the dollars in the table; the others are in the JSON
# Part 5's real Redis replay at 0.1: these messages (1-based) were hits.
REAL_REDIS_HITS_AT_0_1 = [16, 18, 19, 20]


# --- 1. the agent, once per message ----------------------------------------------------------


async def run_agent(questions: list[str]) -> list[dict]:
    """Answer, retrieved papers, tokens and cache rules for each message (saved, reused)."""
    if os.path.exists(RUNS_PATH):
        with open(RUNS_PATH) as f:
            runs = json.load(f)
        if [r["question"] for r in runs] == questions:
            print(f"agent runs: reusing {RUNS_PATH}")
            return runs
    structlog.contextvars.bind_contextvars(trace_tags=["p08-eval"])  # never "production"
    runs = []
    async with Client(MCP_SERVER) as client:
        agent = build_agent(await load_tools(client))  # stateless
        for i, question in enumerate(questions, 1):
            with get_usage_metadata_callback() as usage:
                messages = await ask_messages(agent, question)
            turn = turn_messages(messages)
            answer, docs = answer_and_docs(messages)
            runs.append(
                {
                    "question": question,
                    "answer": answer,
                    "docs": docs,
                    "tokens_in": sum(u["input_tokens"] for u in usage.usage_metadata.values()),
                    "tokens_out": sum(u["output_tokens"] for u in usage.usage_metadata.values()),
                    "bypass": why_bypass(question),
                    "not_stored": why_not_store(turn),
                }
            )
            print(f"  agent {i}/{len(questions)}", end="\r", flush=True)
    get_client().flush()
    os.makedirs(LOCAL, exist_ok=True)
    with open(RUNS_PATH, "w") as f:
        json.dump(runs, f, indent=1)
    print()
    return runs


# --- 2. the cache, simulated ------------------------------------------------------------------


def embed(texts: list[str]) -> np.ndarray:
    vectorizer = OllamaTextVectorizer(
        model=settings.ollama_embed_model, host=str(settings.ollama_host)
    )
    vectors = np.array(vectorizer.embed_many(texts))
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def cosine_distances(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return 1 - a @ b.T  # rows are unit vectors, so a.b = cosine similarity


def simulate(runs: list[dict], dist: np.ndarray, threshold: float) -> list[tuple[str, int]]:
    """Per message: (status, index of the run whose answer the user gets). Like ask_cached()."""
    stored: list[int] = []
    served = []
    for i, run in enumerate(runs):
        if run["bypass"]:
            served.append(("bypass", i))
            continue
        if stored:
            j = min(stored, key=lambda s: dist[i, s])  # the nearest stored message
            if dist[i, j] <= threshold:
                served.append(("hit", j))
                continue
        served.append(("miss", i))
        if run["not_stored"] is None:
            stored.append(i)
    return served


def check_simulation(runs: list[dict], dist: np.ndarray) -> list[int]:
    hits = [i + 1 for i, (s, _) in enumerate(simulate(runs, dist, 0.1)) if s == "hit"]
    print(f"simulated hits at 0.1: {hits}  (real Redis in part 5: {REAL_REDIS_HITS_AT_0_1})")
    return hits


# --- 3. quality --------------------------------------------------------------------------------


def grade_all(runs: list[dict], pairs: set[tuple[int, int]]) -> dict[str, dict]:
    """Judge each (asked i, answer from j) once; grades are saved and reused across runs."""
    grades: dict[str, dict] = {}
    if os.path.exists(GRADES_PATH):
        with open(GRADES_PATH) as f:
            saved = json.load(f)
        if saved.get("judge_model") == JUDGE_MODEL:
            grades = saved["grades"]
    todo = sorted(p for p in pairs if f"{p[0]}:{p[1]}" not in grades)
    corpus = load_corpus() if todo else {}
    for n, (i, j) in enumerate(todo, 1):
        grade = judge(runs[i]["question"], runs[j]["answer"], runs[j]["docs"], corpus)
        grades[f"{i}:{j}"] = {"pass": grade["pass"], "reason": grade["reason"]}
        print(f"  judge {n}/{len(todo)}", end="\r", flush=True)
        with open(GRADES_PATH, "w") as f:  # after each one: stop and resume is fine
            json.dump({"judge_model": JUDGE_MODEL, "grades": grades}, f, indent=1)
    if todo:
        print()
    return grades


def cost(runs: list[dict], ran: list[int], model: str) -> float:
    p_in, p_out = PRICES[model]
    return sum(runs[i]["tokens_in"] * p_in + runs[i]["tokens_out"] * p_out for i in ran) / 1e6


# --- 4. probes ---------------------------------------------------------------------------------


def probe_distances() -> dict[str, list[float]]:
    with open(PROBES_PATH) as f:
        items = json.load(f)["items"]
    kinds = ("paraphrase", "opposite", "other_subject")
    vectors = embed([it[k] for it in items for k in ("base", *kinds)]).reshape(len(items), 4, -1)
    return {
        kind: [float(cosine_distances(v[0:1], v[k : k + 1])[0, 0]) for v in vectors]
        for k, kind in enumerate(kinds, start=1)
    }


# --- main --------------------------------------------------------------------------------------


def main() -> None:
    questions = load_traffic()
    runs = asyncio.run(run_agent(questions))
    vectors = embed(questions)
    dist = cosine_distances(vectors, vectors)
    simulated_hits = check_simulation(runs, dist)

    plans = {t: simulate(runs, dist, t) for t in THRESHOLDS}
    pairs = {(i, i) for i in range(len(runs))}  # without a cache: own answers
    pairs |= {(i, j) for plan in plans.values() for i, (_, j) in enumerate(plan)}
    grades = grade_all(runs, pairs)

    n = len(runs)
    off_pass = sum(grades[f"{i}:{i}"]["pass"] for i in range(n)) / n
    off_cost = {m: cost(runs, list(range(n)), m) for m in PRICES}
    probes = probe_distances()

    rows = []
    for t, plan in plans.items():
        hits = [(i, j) for i, (s, j) in enumerate(plan) if s == "hit"]
        ran = [i for i, (s, _) in enumerate(plan) if s != "hit"]
        on_cost = {m: cost(runs, ran, m) for m in PRICES}
        on_pass = sum(grades[f"{i}:{j}"]["pass"] for i, (_, j) in enumerate(plan)) / n
        rows.append(
            {
                "threshold": t,
                "hits": len(hits),
                "hit_rate": round(len(hits) / n, 3),
                "saved_pct": {m: round(100 * (1 - on_cost[m] / off_cost[m]), 1) for m in PRICES},
                "est_usd": {m: round(on_cost[m], 5) for m in PRICES},
                "judge_pass_rate": round(on_pass, 3),
                "quality_drop_pts": round(100 * (off_pass - on_pass), 1),
                "verdict_flips": sum(
                    verdicts(runs[i]["answer"])[:1] != verdicts(runs[j]["answer"])[:1]
                    for i, j in hits
                ),
                "hit_pairs": [[i + 1, j + 1] for i, j in hits],  # 1-based, message numbers
                "probe_paraphrase_hit_pct": pct(probes["paraphrase"], t),
                "probe_false_hit_pct": pct(probes["opposite"] + probes["other_subject"], t),
            }
        )

    result = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "traffic": f"{n} messages, data/local/p07/raw_traces.jsonl (oldest first)",
        "judge_model": JUDGE_MODEL,
        "judge_pass_rate_no_cache": round(off_pass, 3),
        "est_usd_no_cache": {m: round(c, 5) for m, c in off_cost.items()},
        "simulation_check": {"simulated_at_0_1": simulated_hits, "real": REAL_REDIS_HITS_AT_0_1},
        "probe_distances": {k: spread(v) for k, v in probes.items()},
        "rows": rows,
    }
    os.makedirs(os.path.dirname(RESULTS_PATH), exist_ok=True)
    with open(RESULTS_PATH, "w") as f:
        json.dump(result, f, indent=2)
    print_table(result)


def spread(values: list[float]) -> dict[str, float]:
    return {
        "min": round(min(values), 3),
        "median": round(float(np.median(values)), 3),
        "max": round(max(values), 3),
    }


def pct(distances: list[float], threshold: float) -> float:
    return round(100 * sum(d <= threshold for d in distances) / len(distances), 1)


def print_table(result: dict) -> None:
    print(f"\nno cache: judge pass rate {result['judge_pass_rate_no_cache']}")
    print("probe distances:", result["probe_distances"])
    print(
        "\n| threshold | hit rate | $ saved | judge pass | quality drop | verdict flips "
        "| probe paraphrase hits | probe false hits |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for r in result["rows"]:
        print(
            f"| {r['threshold']} | {100 * r['hit_rate']:.0f}% | {r['saved_pct'][PRICE_MODEL]}% "
            f"| {r['judge_pass_rate']} | {r['quality_drop_pts']} pts | {r['verdict_flips']} "
            f"| {r['probe_paraphrase_hit_pct']}% | {r['probe_false_hit_pct']}% |"
        )


if __name__ == "__main__":
    main()
