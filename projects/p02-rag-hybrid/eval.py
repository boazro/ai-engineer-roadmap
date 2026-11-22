"""Grade rag_agent_v2 on golden_set.json and print a score table.

Run (from this folder): uv run python eval.py   (saves results/regression_qwen3.json)
"""

import json
from pathlib import Path

import pandas as pd
from langchain_ollama import ChatOllama
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from rag_agent_v2 import MODEL_NAME, rag_agent, retriever

HERE = Path(__file__).resolve().parent
langfuse = get_client()
judge_llm = ChatOllama(model=MODEL_NAME, temperature=0)

JUDGE_PROMPT = """Grade the system answer against the reference answer.
Question: {question}
Reference answer: {expected}
System answer: {answer}

CORRECT = has all key facts. PARTIAL = some right, some missing or wrong. WRONG = key facts wrong.
If the reference is "Not in the document.", CORRECT only if the system says it can't find it.
Reply with one word: CORRECT, PARTIAL or WRONG."""


# Retrieval check: of the pages that hold the answer, what share is in the top-5 chunks?
# None for unanswerable questions (there is no right page to find).
def recall_at_5(question: str, source_pages: list[int]) -> float | None:
    if not source_pages:
        return None
    found_pages = {doc.metadata["page"] for doc in retriever.invoke(question)}
    return len(found_pages & set(source_pages)) / len(source_pages)


# Cheap answer check: do all the expected keywords appear in the answer? (1.0 / 0.0)
def keywords_found(answer: str, keywords: list[str]) -> float | None:
    if not keywords:
        return None
    return float(all(k.lower() in answer.lower() for k in keywords))


# Smart answer check: an LLM compares the answer to the reference. CORRECT=1, PARTIAL=0.5, WRONG=0.
def judge(question: str, expected: str, answer: str) -> float:
    prompt = JUDGE_PROMPT.format(question=question, expected=expected, answer=answer)
    verdict = str(judge_llm.invoke(prompt).content).upper()
    if "CORRECT" in verdict:
        return 1.0
    if "PARTIAL" in verdict:
        return 0.5
    return 0.0


# Run the agent on one question with Langfuse tracing. Returns the answer and its trace id.
def ask_agent(question: str) -> tuple[str, str | None]:
    handler = CallbackHandler()
    result = rag_agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"callbacks": [handler]},
    )
    return str(result["messages"][-1].content), handler.last_trace_id


# Grade every question, then print one row per question and the averages per question type.
def main() -> None:
    golden = json.loads((HERE / "golden_set.json").read_text())

    rows = []
    for q in golden:
        print(f"[{q['id']}] {q['question']}")
        answer, trace_id = ask_agent(q["question"])
        scores = {
            "recall@5": recall_at_5(q["question"], q["source_pages"]),
            "keywords": keywords_found(answer, q["must_contain"]),
            "judge": judge(q["question"], q["expected_answer"], answer),
        }
        # Attach the scores to the trace, so failing questions can be filtered in Langfuse.
        for name, value in scores.items():
            if trace_id and value is not None:
                langfuse.create_score(trace_id=trace_id, name=name, value=value)

        rows.append({"id": q["id"], "type": q["type"], **scores, "answer": answer})
    langfuse.flush()

    # A DataFrame is a table: one row per question, one column per field.
    # None becomes NaN, which mean() skips and to_string() shows as "-".
    df = pd.DataFrame(rows)
    metrics = ["recall@5", "keywords", "judge"]
    print("\n" + df[["id", "type", *metrics]].to_string(index=False, na_rep="-"))

    # groupby("type") splits the table by question type; mean() averages each metric per type.
    summary = df.groupby("type")[metrics].mean()
    summary.loc["ALL"] = df[metrics].mean()
    print("\n" + summary.round(2).to_string(na_rep="-"))

    (HERE / "results").mkdir(exist_ok=True)
    df.to_json(HERE / "results" / "regression_qwen3.json", orient="records", indent=2)


if __name__ == "__main__":
    main()
