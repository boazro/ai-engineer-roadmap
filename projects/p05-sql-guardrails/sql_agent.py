"""p05: a small agent with one tool, query_db, so the project's code stays in focus.

The full agent (SciFact over MCP, memory, approvals, streaming) lives in p04's rag_agent_v4.py.
It is copied forward again when a later project needs it; the guarded query_db plugs into it.

    uv run --package p05-sql-guardrails python projects/p05-sql-guardrails/sql_agent.py
"""

import os

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_ollama import ChatOllama
from sql_tool import query_db

load_dotenv()

SYSTEM_PROMPT = """
You answer questions about a music store database (artists, albums, tracks, genres, playlists, customers, invoices).
Always call query_db with the question. If it returns an error, call it again with a clearer question.
Answer in plain words, only from the rows it returns.
"""  # noqa: E501


def build_agent():
    return create_agent(
        model=ChatOllama(model=os.getenv("OLLAMA_MODEL", "llama3.2"), temperature=0),
        tools=[query_db],
        system_prompt=SYSTEM_PROMPT,
    )


def ask(agent, question: str) -> str:
    """Run one question. Prints each SQL tool call, returns the final answer."""
    result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    for msg in result["messages"]:
        for call in getattr(msg, "tool_calls", []):
            print(f"[tool call] {call['name']}({call['args']})")
        if msg.type == "tool":
            print(f"[tool result]\n{msg.content}\n")
    return result["messages"][-1].content


if __name__ == "__main__":
    agent = build_agent()
    print("=== MUSIC STORE SQL AGENT ('exit' to quit) ===")
    while (question := input("\nQuestion: ").strip()).lower() not in ("exit", "quit"):
        print(ask(agent, question))
