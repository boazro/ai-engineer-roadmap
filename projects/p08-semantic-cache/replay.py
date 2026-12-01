"""p08 part 5: replay the logged traffic with the cache off and on, and compare.

The traffic is the 30 user messages exported from Langfuse in p07 (data/local/p07/
raw_traces.jsonl), in the order they arrived, duplicates and typos included: that is what a
cache sees in real life. Each message is a stateless request (no thread), like /chat without
a thread_id.

Two modes over the same messages:
- off: the agent answers every message.
- on: ask_cached() with an empty cache (its own Redis index, "p08_replay"), so the first
  message of each kind is a miss and later similar ones can hit.

Fair timing: the first version ran all of "off", then all of "on". The "on" misses came out
~45% faster than the same questions in "off" (9.2 s -> 5.1 s median), without any cache
involved: Ollama reuses work for a prompt it just saw, so whatever runs second looks faster.
Now each message runs in both modes back to back, and the order alternates (off first on
odd messages, on first on even ones), so neither mode gets the warm run every time.

Per pass: hit / miss / bypass counts, tokens the model used, p50/p95 latency, and the dollar
cost if the same tokens went to Claude. We run Ollama ($0), so the dollars are an estimate:
Ollama's token counts x Claude list prices (Claude's tokenizer counts a bit differently).
Quality is not measured here: a hit may be a wrong answer. Part 6 grades that with the judge.

    uv run --package p08-semantic-cache python projects/p08-semantic-cache/replay.py
    ... replay.py --threshold 0.05     # another distance threshold for the "on" pass

Out: results/replay.json (numbers only, committed) and data/local/p08/replay_items.jsonl
(per message, with the text: git-ignored, the logs hold personal data).
"""

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime

import structlog
from langchain_core.callbacks import get_usage_metadata_callback
from langfuse import get_client
from mcp import Client
from mcp_tools import load_tools
from rag_agent_v8 import MCP_SERVER, ask, ask_cached, build_agent
from semantic_cache import make_cache

HERE = os.path.dirname(os.path.abspath(__file__))
TRAFFIC_PATH = os.path.join(HERE, "..", "..", "data", "local", "p07", "raw_traces.jsonl")
ITEMS_PATH = os.path.join(HERE, "..", "..", "data", "local", "p08", "replay_items.jsonl")
RESULTS_PATH = os.path.join(HERE, "results", "replay.json")

# $ per 1M tokens (input, output). Claude list prices, checked 2026-12-01.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


def load_traffic(path: str = TRAFFIC_PATH) -> list[str]:
    """The user messages, oldest first."""
    with open(path) as f:
        rows = [json.loads(line) for line in f]
    rows.sort(key=lambda r: r["timestamp"])
    return [json.loads(r["input"])["messages"][0]["content"] for r in rows]


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile: the value q% of the requests were at or under."""
    ordered = sorted(values)
    rank = max(1, round(q / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


async def run_one(agent, question: str, cache) -> dict:
    start = time.perf_counter()
    # Counts the tokens of every model call made inside this block (none on a hit).
    with get_usage_metadata_callback() as usage:
        if cache is None:
            answer, status = await ask(agent, question), "off"
        else:
            answer, status = await ask_cached(agent, cache, question, tenant="replay")
    return {
        "status": status,
        "seconds": round(time.perf_counter() - start, 3),
        "tokens_in": sum(u["input_tokens"] for u in usage.usage_metadata.values()),
        "tokens_out": sum(u["output_tokens"] for u in usage.usage_metadata.values()),
        "question": question,
        "answer": answer,
    }


async def run_both(agent, questions: list[str], cache) -> tuple[list[dict], list[dict]]:
    """Each message in both modes, back to back, alternating which goes first."""
    off, on = [], []
    for i, question in enumerate(questions, 1):
        if i % 2:
            off.append(await run_one(agent, question, None))
            on.append(await run_one(agent, question, cache))
        else:
            on.append(await run_one(agent, question, cache))
            off.append(await run_one(agent, question, None))
        print(
            f"  {i:2}/{len(questions)} off {off[-1]['seconds']:6.2f}s | "
            f"on {on[-1]['status']:6} {on[-1]['seconds']:6.2f}s",
            flush=True,
        )
    return off, on


def summarize(items: list[dict]) -> dict:
    seconds = [it["seconds"] for it in items]
    tokens_in = sum(it["tokens_in"] for it in items)
    tokens_out = sum(it["tokens_out"] for it in items)
    counts = {s: sum(it["status"] == s for it in items) for s in ("off", "hit", "miss", "bypass")}
    return {
        "requests": len(items),
        **{k: v for k, v in counts.items() if v},
        "hit_rate": round(counts["hit"] / len(items), 3),
        "agent_runs": len(items) - counts["hit"],
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "p50_s": round(percentile(seconds, 50), 3),
        "p95_s": round(percentile(seconds, 95), 3),
        "total_s": round(sum(seconds), 1),
        "est_usd": {
            model: round((tokens_in * p_in + tokens_out * p_out) / 1e6, 5)
            for model, (p_in, p_out) in PRICES.items()
        },
    }


async def main(threshold: float | None) -> None:
    questions = load_traffic()
    # Tag these runs p08-eval: export_traces.py must never take the replay as real traffic.
    structlog.contextvars.bind_contextvars(trace_tags=["p08-eval"])
    cache = make_cache(distance_threshold=threshold, name="p08_replay")
    await cache.aclear()  # start empty, like a cache on its first day

    async with Client(MCP_SERVER) as client:
        agent = build_agent(await load_tools(client))  # stateless, like the gate
        print(f"{len(questions)} messages, cache off and on (threshold {cache.distance_threshold})")
        off, on = await run_both(agent, questions, cache)
    get_client().flush()

    result = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "traffic": "data/local/p07/raw_traces.jsonl (Langfuse export, oldest first)",
        "distance_threshold": cache.distance_threshold,
        "prices_usd_per_mtok": PRICES,
        "off": summarize(off),
        "on": summarize(on),
        # Per message, without the text (that stays in data/local).
        "statuses_on": [it["status"] for it in on],
    }
    off_cost, on_cost = result["off"]["est_usd"], result["on"]["est_usd"]
    result["saved_pct"] = {
        m: round(100 * (1 - on_cost[m] / off_cost[m]), 1) if off_cost[m] else 0.0 for m in PRICES
    }

    os.makedirs(os.path.dirname(RESULTS_PATH), exist_ok=True)
    with open(RESULTS_PATH, "w") as f:
        json.dump(result, f, indent=2)
    os.makedirs(os.path.dirname(ITEMS_PATH), exist_ok=True)
    with open(ITEMS_PATH, "w") as f:
        for i, (off_item, on_item) in enumerate(zip(off, on, strict=True), 1):
            f.write(json.dumps({"i": i, "off": off_item, "on": on_item}) + "\n")

    print(f"\n{'':22}{'cache off':>12}{'cache on':>12}")
    for key in ("agent_runs", "hit_rate", "tokens_in", "tokens_out", "p50_s", "p95_s", "total_s"):
        print(f"{key:22}{result['off'][key]:>12}{result['on'][key]:>12}")
    for model in PRICES:
        print(
            f"{'$ if ' + model:22}{off_cost[model]:>12.4f}{on_cost[model]:>12.4f}"
            f"   saved {result['saved_pct'][model]}%"
        )
    print(f"\nsaved {RESULTS_PATH}")


if __name__ == "__main__":
    args = sys.argv[1:]
    threshold = float(args[args.index("--threshold") + 1]) if "--threshold" in args else None
    asyncio.run(main(threshold))
