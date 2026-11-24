"""Measure p03 through MCP, over the real stdio transport, against the p02 baselines.

Two parts:
1. retrieval: the 300 SciFact claims from scifact_golden.json go through search_papers
   (tools/call). Same retriever, so recall/MRR/nDCG must equal p02's hybrid+rerank row exactly;
   any difference means the MCP layer changed something. Also measures the latency MCP adds.
2. agent: rag_agent_v4 (llama3.2, tools over MCP) answers the same 50 claims as p02's
   citation.py. Scored the same way: verdict accuracy, and are the [doc:ID]s grounded in what
   search_papers actually returned. Unlike p02, the agent decides what to search and how often.

p04: the agent part is a regression check. The agent runs stateless (no checkpointer, no
store), so it must score like p03. "agent_by_hand" runs the same check on graph_by_hand.py.

This process never imports the retriever: everything comes from the server.
    uv run --package p04-agent-memory-hitl python \
        projects/p04-agent-memory-hitl/eval_mcp.py [retrieval|agent|agent_by_hand]
"""

import asyncio
import contextlib
import json
import os
import random
import sys
import time

import pandas as pd
from citation import SAMPLE_SIZE, load_labels, parse, verify
from graph_by_hand import build_agent_by_hand
from langchain_core.messages import ToolMessage
from mcp import Client
from mcp_tools import load_tools
from metrics import mrr, ndcg_at, recall_at
from rag_agent_v4 import MCP_SERVER, ask_messages, build_agent

pd.set_option("display.width", 200)  # print all columns of the comparison table

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(HERE, "results")
P02_RESULTS = os.path.join(HERE, "..", "p02-rag-hybrid", "results")
P03_RESULTS = os.path.join(HERE, "..", "p03-mcp-server", "results")


def save(name: str, df: pd.DataFrame, summary: dict) -> None:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    df.to_json(os.path.join(RESULTS_DIR, f"{name}.json"), orient="records", indent=2)
    with open(os.path.join(RESULTS_DIR, f"{name}_summary.json"), "w") as f:
        json.dump({k: round(float(v), 4) for k, v in summary.items()}, f, indent=2)


# ---------------------------------------------------------------- 1. retrieval parity


async def eval_retrieval(client: Client) -> None:
    with open(os.path.join(HERE, "scifact_golden.json")) as f:
        golden = json.load(f)

    rows = []
    for i, q in enumerate(golden, start=1):
        start = time.perf_counter()
        result = await client.call_tool(
            "search_papers", {"query": q["question"], "max_results": 10}
        )
        ms = (time.perf_counter() - start) * 1000
        # structured_content: read doc_ids as data, no text parsing.
        ranked = [p["doc_id"] for p in result.structured_content["papers"]]  # pyright: ignore[reportOptionalSubscript]
        relevant = set(q["relevant_doc_ids"])
        rows.append(
            {
                "id": q["id"],
                "recall@5": recall_at(ranked, relevant, 5),
                "recall@10": recall_at(ranked, relevant, 10),
                "MRR@10": mrr(ranked, relevant),
                "nDCG@10": ndcg_at(ranked, relevant, 10),
                "ms": ms,
            }
        )
        if i % 50 == 0:
            print(f"retrieval: {i}/{len(golden)}")

    df = pd.DataFrame(rows)
    summary = {
        **df[["recall@5", "recall@10", "MRR@10", "nDCG@10"]].mean().to_dict(),
        "ms p50": df["ms"].median(),
        "ms p95": df["ms"].quantile(0.95),
    }
    with open(os.path.join(P02_RESULTS, "scifact_summary.json")) as f:
        p02 = json.load(f)["hybrid+rerank"]
    table = pd.DataFrame({"p02 direct": pd.Series(p02), "p03 via MCP": pd.Series(summary)})
    print(table.loc[list(summary)].round(4))
    save("mcp_retrieval", df, summary)


# ---------------------------------------------------------------- 2. agent over MCP


def shown_doc_ids(messages: list) -> list[str]:
    """Every doc_id that search_papers returned during the run, over all of the agent's calls."""
    shown = []
    for m in messages:
        if isinstance(m, ToolMessage) and m.name == "search_papers":
            # A tool error message isn't JSON results: skip it.
            with contextlib.suppress(json.JSONDecodeError, KeyError):
                shown += [p["doc_id"] for p in json.loads(str(m.content))["papers"]]
    return list(dict.fromkeys(shown))


async def eval_agent(client: Client, build=build_agent, name: str = "mcp_agent") -> None:
    agent = build(await load_tools(client))
    labels = load_labels()
    claim_ids = random.Random(0).sample(sorted(labels), SAMPLE_SIZE)  # same 50 as citation.py

    rows = []
    for i, cid in enumerate(claim_ids, start=1):
        gold = labels[cid]
        start = time.perf_counter()
        messages = await ask_messages(agent, gold["claim"])
        seconds = time.perf_counter() - start
        reply = str(messages[-1].content)
        shown = shown_doc_ids(messages)
        verdict, cited = parse(reply)
        rows.append(
            {
                "id": cid,
                "gold": gold["verdict"],
                "verdict": verdict,
                "correct_verdict": verdict == gold["verdict"],
                "n_searches": sum(isinstance(m, ToolMessage) for m in messages),
                **verify(cited, shown, gold["evidence"]),
                "s": seconds,
                "reply": reply,
            }
        )
        print(f"[{i}/{SAMPLE_SIZE}] gold={gold['verdict']} got={verdict} cited={cited}")

    df = pd.DataFrame(rows)
    summary = {
        "claims": len(df),
        "verdict accuracy": df["correct_verdict"].mean(),
        "unparseable replies": df["verdict"].isna().mean(),
        "replies with >=1 citation": (df["n_cited"] > 0).mean(),
        "fabricated citation rate": df["n_fabricated"].sum() / max(df["n_cited"].sum(), 1),
        "citation precision": df["cite_precision"].mean(),
        "citation recall": df["cite_recall"].mean(),
        "searches / claim (mean)": df["n_searches"].mean(),
        "s / claim (p50)": df["s"].median(),
    }
    with open(os.path.join(P02_RESULTS, "citations_summary.json")) as f:
        p02 = json.load(f)
    with open(os.path.join(P03_RESULTS, "mcp_agent_summary.json")) as f:
        p03 = json.load(f)
    table = pd.DataFrame(
        {
            "p02 fixed pipeline": pd.Series(p02),
            "p03 agent via MCP": pd.Series(p03),
            f"p04 {build.__name__}": pd.Series(summary),
        }
    )
    print(table.loc[list(summary)].round(3))
    print("\nVerdict accuracy by gold label:")
    print(df.groupby("gold")["correct_verdict"].agg(["mean", "count"]).round(3))
    save(name, df, summary)


async def main(parts: list[str]) -> None:
    async with Client(MCP_SERVER) as client:  # one server process for the whole run
        if "retrieval" in parts:
            await eval_retrieval(client)
        if "agent" in parts:
            await eval_agent(client)
        if "agent_by_hand" in parts:
            await eval_agent(client, build_agent_by_hand, "mcp_agent_by_hand")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["retrieval", "agent"]))
