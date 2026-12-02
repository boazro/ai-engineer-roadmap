"""p10 part 1: LLM-orchestrated. The model picks the tools and the order."""

import os
import sys
import time

from db import run_query, schema_text
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_ollama import ChatOllama
from questions import QUESTIONS

load_dotenv()

MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

SYSTEM_PROMPT = """You answer questions about a music store database.
Use get_schema to see the tables, then run_sql to run one PostgreSQL SELECT.
If run_sql returns an error, fix the SQL and try again.
Answer in one short sentence, only from the rows."""


@tool
def get_schema() -> str:
    """List the database tables and their columns."""
    return schema_text()


@tool
def run_sql(sql: str) -> str:
    """Run one PostgreSQL SELECT query and return the rows (or an error)."""
    return run_query(sql)


def build_agent():
    model = ChatOllama(model=MODEL, temperature=0, reasoning=False)  # no <think>: faster
    return create_agent(model=model, tools=[get_schema, run_sql], system_prompt=SYSTEM_PROMPT)


def ask(agent, question: str) -> dict:
    start = time.perf_counter()
    result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    seconds = time.perf_counter() - start
    ai_msgs = [m for m in result["messages"] if m.type == "ai"]
    tool_calls = [c for m in ai_msgs for c in m.tool_calls]
    return {
        "answer": ai_msgs[-1].content,
        "llm_calls": len(ai_msgs),
        "tool_calls": [f"{c['name']}({c['args']})" for c in tool_calls],
        "tokens": sum((m.usage_metadata or {}).get("total_tokens", 0) for m in ai_msgs),
        "seconds": round(seconds, 1),
    }


if __name__ == "__main__":
    agent = build_agent()
    questions = [" ".join(sys.argv[1:])] if sys.argv[1:] else [q["question"] for q in QUESTIONS]
    for question in questions:
        out = ask(agent, question)
        print(f"\nQ: {question}")
        for call in out["tool_calls"]:
            print(f"  [tool] {call}")
        print(f"A: {out['answer']}")
        print(f"   {out['llm_calls']} LLM calls, {out['tokens']} tokens, {out['seconds']} s")
