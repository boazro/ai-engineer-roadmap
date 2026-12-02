"""p10 part 3: app-orchestrated. Our code runs fixed steps; the model fills in two of them."""

import sys
import time

from db import run_query
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_ollama import ChatOllama
from questions import QUESTIONS
from structured import MODEL, write_sql

MAX_TRIES = 2

ANSWER_PROMPT = """Answer the question in one short sentence, only from these rows:
{rows}"""


def answer(question: str, rows: str) -> str:
    model = ChatOllama(model=MODEL, temperature=0, reasoning=False)
    reply = model.invoke(
        [
            {"role": "system", "content": ANSWER_PROMPT.format(rows=rows)},
            {"role": "user", "content": question},
        ]
    )
    return reply.text


def ask(question: str) -> dict:
    start = time.perf_counter()
    llm_calls, tool_calls, feedback = 0, [], ""
    with get_usage_metadata_callback() as usage:
        for _ in range(MAX_TRIES):
            query = write_sql(question, feedback)
            llm_calls += 1
            rows = run_query(query.sql)
            tool_calls.append(f"run_query({' '.join(query.sql.split())})")
            if not rows.startswith("Error"):
                break
            feedback = f"This SQL failed:\n{query.sql}\n{rows}\nWrite a fixed query."
        if rows.startswith("Error"):
            text = "Sorry, I couldn't answer that."
        else:
            text = answer(question, rows)
            llm_calls += 1
    return {
        "answer": text,
        "llm_calls": llm_calls,
        "tool_calls": tool_calls,
        "tokens": sum(u["total_tokens"] for u in usage.usage_metadata.values()),
        "seconds": round(time.perf_counter() - start, 1),
    }


if __name__ == "__main__":
    questions = [" ".join(sys.argv[1:])] if sys.argv[1:] else [q["question"] for q in QUESTIONS]
    for question in questions:
        out = ask(question)
        print(f"\nQ: {question}")
        for call in out["tool_calls"]:
            print(f"  [step] {call}")
        print(f"A: {out['answer']}")
        print(f"   {out['llm_calls']} LLM calls, {out['tokens']} tokens, {out['seconds']} s")
