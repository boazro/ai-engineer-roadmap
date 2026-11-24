"""Answer SciFact claims with cited sources, then verify the citations.

For each claim: retrieve with hybrid + rerank (the best row of the ablation), give the top 5
abstracts to the LLM tagged as [doc:ID], ask for a verdict with a [doc:ID] after each sentence,
then check the citations in code. Run load_scifact.py first.
    uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/citation.py
"""

import json
import os
import random
import re
import time

import pandas as pd
from langchain_ollama import ChatOllama
from load_scifact import load_rows

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(HERE, "results")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2")
TOP_N = 5  # abstracts shown to the LLM
SAMPLE_SIZE = 50  # LLM calls are slow; 50 claims is enough to see the pattern
VERDICTS = ["SUPPORT", "CONTRADICT", "NOT_ENOUGH_INFO"]

llm = ChatOllama(model=MODEL_NAME, temperature=0)  # temperature 0: same input -> same output

PROMPT = """You check scientific claims against research abstracts.

Claim: {claim}

Abstracts:
{abstracts}

Decide if the abstracts SUPPORT the claim, CONTRADICT it, or give NOT_ENOUGH_INFO.
Reply in exactly this format:
VERDICT: <SUPPORT | CONTRADICT | NOT_ENOUGH_INFO>
EXPLANATION: <2-3 sentences. End every sentence with the abstract it uses, like [doc:12345]. Cite only the IDs above.>
"""  # noqa: E501


# ---------------------------------------------------------------- labels


def load_labels() -> dict[str, dict]:
    """Gold verdict and evidence docs per claim, from the original SciFact release.

    BEIR's qrels say which docs are relevant, but not whether they support or contradict the
    claim, so the verdict comes from allenai/scifact. The parquet revision is plain data, so no
    dataset script (remote code) has to run. The file has one row per (claim, evidence doc), so
    rows are merged per claim.
    """
    rows = load_rows(
        "allenai/scifact", data_dir="claims", revision="refs/convert/parquet", split="validation"
    )
    labels: dict[str, dict] = {}
    for row in rows:
        claim = labels.setdefault(
            str(row["id"]), {"claim": row["claim"], "verdict": "NOT_ENOUGH_INFO", "evidence": set()}
        )
        if row["evidence_label"]:  # empty label = no evidence for this claim
            claim["verdict"] = row["evidence_label"]
            claim["evidence"].add(row["evidence_doc_id"])
    return labels


# ---------------------------------------------------------------- answer + parse


def answer(claim: str, doc_ids: list[str]) -> str:
    from eval_retrieval import doc_text  # lazy: importing loads the retriever

    abstracts = "\n\n".join(f"[doc:{d}] {doc_text[d]}" for d in doc_ids)
    return str(llm.invoke(PROMPT.format(claim=claim, abstracts=abstracts)).text)


def parse(text: str) -> tuple[str | None, list[str]]:
    """Pull the verdict and every [doc:ID] out of the model's reply."""
    match = re.search(r"VERDICT:\s*(SUPPORT|CONTRADICT|NOT_ENOUGH_INFO)", text)
    cited = re.findall(r"\[doc:\s*(\d+)\]", text)
    return (match.group(1) if match else None), list(dict.fromkeys(cited))  # dedupe, keep order


# ---------------------------------------------------------------- verify


def verify(cited: list[str], shown: list[str], evidence: set[str]) -> dict:
    """Two checks on the citations.

    Grounded: was every cited ID one of the abstracts we showed? A citation outside that list
    was made up by the model (fabricated).
    Correct: do the cited IDs match SciFact's gold evidence docs? Only meaningful when the claim
    has evidence, so precision and recall are None for NOT_ENOUGH_INFO claims.
    """
    fabricated = [d for d in cited if d not in shown]
    correct = [d for d in cited if d in evidence]
    return {
        "n_cited": len(cited),
        "n_fabricated": len(fabricated),
        "cite_precision": len(correct) / len(cited) if evidence and cited else None,
        "cite_recall": len(set(correct)) / len(evidence) if evidence else None,
    }


# ---------------------------------------------------------------- run


def main() -> None:
    # Imported here, not at the top: eval_mcp.py reuses load_labels/parse/verify without
    # loading a second copy of the retriever.
    from eval_retrieval import hybrid_rerank

    labels = load_labels()
    # Fixed seed: the same 50 claims every run.
    claim_ids = random.Random(0).sample(sorted(labels), SAMPLE_SIZE)

    rows = []
    for i, cid in enumerate(claim_ids, start=1):
        gold = labels[cid]
        start = time.perf_counter()
        shown = hybrid_rerank(gold["claim"])[:TOP_N]
        retrieve_s = time.perf_counter() - start
        reply = answer(gold["claim"], shown)
        total_s = time.perf_counter() - start

        verdict, cited = parse(reply)
        rows.append(
            {
                "id": cid,
                "gold": gold["verdict"],
                "verdict": verdict,
                "correct_verdict": verdict == gold["verdict"],
                **verify(cited, shown, gold["evidence"]),
                "retrieve_s": retrieve_s,
                "llm_s": total_s - retrieve_s,
                "reply": reply,
            }
        )
        print(f"[{i}/{SAMPLE_SIZE}] {cid}: gold={gold['verdict']} got={verdict} cited={cited}")

    df = pd.DataFrame(rows)
    summary = {
        "claims": len(df),
        "verdict accuracy": df["correct_verdict"].mean(),
        "unparseable replies": df["verdict"].isna().mean(),
        "replies with >=1 citation": (df["n_cited"] > 0).mean(),
        "fabricated citation rate": df["n_fabricated"].sum() / max(df["n_cited"].sum(), 1),
        "citation precision": df["cite_precision"].mean(),  # mean skips None (NEI claims)
        "citation recall": df["cite_recall"].mean(),
        "retrieve s / claim (p50)": df["retrieve_s"].median(),
        "LLM s / claim (p50)": df["llm_s"].median(),
    }
    print(pd.Series(summary).round(3).to_string())
    print("\nVerdict accuracy by gold label:")
    print(df.groupby("gold")["correct_verdict"].agg(["mean", "count"]).round(3))

    os.makedirs(RESULTS_DIR, exist_ok=True)
    df.to_json(os.path.join(RESULTS_DIR, "citations.json"), orient="records", indent=2)
    with open(os.path.join(RESULTS_DIR, "citations_summary.json"), "w") as f:
        json.dump({k: round(float(v), 4) for k, v in summary.items()}, f, indent=2)


if __name__ == "__main__":
    main()
