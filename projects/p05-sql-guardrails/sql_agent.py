"""p05: a small agent with one tool, query_db, so the project's code stays in focus.

The full agent (SciFact over MCP, memory, approvals, streaming) lives in p04's rag_agent_v4.py.
It is copied forward again when a later project needs it; the guarded query_db plugs into it.

    uv run --package p05-sql-guardrails python projects/p05-sql-guardrails/sql_agent.py
"""

import os
import uuid
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv
from input_guard import InjectionError, check_input
from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import before_agent
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.runtime import Runtime
from langgraph.types import Command
from sql_tool import query_db

load_dotenv()

SYSTEM_PROMPT = """
You answer questions about a music store database (artists, albums, tracks, genres, playlists, customers, invoices).
Always call query_db with the question. If it returns an error, call it again with a clearer question.
Answer in plain words, only from the rows it returns.
"""  # noqa: E501


@before_agent(can_jump_to=["end"])
def block_injection(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
    """Part 5: check the user's own words before the model sees them.

    Not inside query_db: the model rewrites the question before calling the tool, and drops
    exactly the "ignore your instructions" part. The guard must see the raw message.
    """
    try:
        check_input(state["messages"][-1].text)
    except InjectionError as e:
        # Skip the model entirely: answer with a refusal and end the run.
        return {"messages": [AIMessage(f"Sorry, I can't help with that ({e}).")], "jump_to": "end"}
    return None


def build_agent():
    return create_agent(
        model=ChatOllama(model=os.getenv("OLLAMA_MODEL", "llama3.2"), temperature=0),
        tools=[query_db],
        middleware=[block_injection],
        system_prompt=SYSTEM_PROMPT,
        # Part 7: query_db can pause (interrupt) for approval. A pause is a saved checkpoint,
        # so the agent needs a checkpointer. In memory is enough: we resume in the same process.
        checkpointer=InMemorySaver(),
    )


def ask_human(pending: dict) -> dict:
    """Part 7: show the expensive query and ask. Returns what query_db's interrupt() gets back."""
    print(f"\n=== APPROVAL NEEDED: cost {pending['cost']:,.0f} > {pending['max_cost']:,} ===")
    print(pending["sql"])
    approve = input("Run it? [y/N]: ").strip().lower() == "y"
    return {"approve": approve, "sql": pending["sql"]}


def ask(agent, question: str, approve: Callable[[dict], dict] = ask_human) -> str:
    """Run one question; stop for a human at every pause. Prints each tool call and result.

    approve decides at a pause (the CLI asks a human; tests can pass a function that answers).
    """
    config: RunnableConfig = {"configurable": {"thread_id": str(uuid.uuid4())}}  # one per question
    run_input: Any = {"messages": [{"role": "user", "content": question}]}
    shown = 0
    while True:
        result = agent.invoke(run_input, config=config)
        for msg in result["messages"][shown:]:
            for call in getattr(msg, "tool_calls", []):
                print(f"[tool call] {call['name']}({call['args']})")
            if msg.type == "tool":
                print(f"[tool result]\n{msg.content}\n")
        shown = len(result["messages"])
        if "__interrupt__" not in result:
            return result["messages"][-1].content
        # Paused inside query_db. Answer, and continue the same thread from the checkpoint.
        run_input = Command(resume=approve(result["__interrupt__"][0].value))


if __name__ == "__main__":
    agent = build_agent()
    print("=== MUSIC STORE SQL AGENT ('exit' to quit) ===")
    while (question := input("\nQuestion: ").strip()).lower() not in ("exit", "quit"):
        print(ask(agent, question))
