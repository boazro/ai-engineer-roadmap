"""p04 agent: the p03 MCP agent, now with memory and (in later parts) human approval.

What changed from rag_agent_v3.py:
- Part 1, short-term memory: a SQLite checkpointer saves the conversation state after every
  step, keyed by thread_id. Restart the program with the same thread_id and the conversation
  continues where it stopped.

Kept from v3: tools from the MCP server, create_agent, the model-call limit, Langfuse tracing.

    uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/rag_agent_v4.py
"""

import asyncio
import os
import sys
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware
from langchain_core.tools import BaseTool
from langchain_ollama import ChatOllama
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from mcp import Client, StdioServerParameters
from mcp_tools import load_tools

load_dotenv()
langfuse_handler = CallbackHandler()

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2")  # must support tool calling

# The same thing as the "course-rag" entry in claude_desktop_config.json: how to start the server.
# sys.executable = this venv's python, so the server runs with the same packages.
MCP_SERVER = StdioServerParameters(
    command=sys.executable,
    args=[os.path.join(HERE, "mcp_server.py")],
)

# Short-term memory lives in this file (git-ignored). One row per saved step, per thread_id.
CHECKPOINT_DB = os.path.join(HERE, "checkpoints.sqlite")

SYSTEM_PROMPT = """
You check scientific claims against research abstracts.
Always call search_papers before answering. If the first results don't cover the claim, search again with different words.
Answer only from the returned abstracts, in exactly this format:
VERDICT: <SUPPORT | CONTRADICT | NOT_ENOUGH_INFO>
EXPLANATION: <2-3 sentences. End every sentence with the abstract it uses, like [doc:12345].>
"""  # noqa: E501

middleware: list[AgentMiddleware[Any, Any]] = [
    ModelCallLimitMiddleware(run_limit=10, exit_behavior="end"),
]


def build_agent(tools: list[BaseTool], checkpointer: BaseCheckpointSaver | None = None):
    # The agent doesn't know these tools come from MCP: to it they are ordinary LangChain tools.
    # No checkpointer = stateless (what eval_mcp.py wants: every claim starts from zero).
    return create_agent(
        model=ChatOllama(model=MODEL_NAME, temperature=0),
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=middleware,
        checkpointer=checkpointer,
    )


def run_config(thread_id: str | None = None) -> dict:
    """The per-run config. thread_id picks which saved conversation to continue."""
    config: dict[str, Any] = {"callbacks": [langfuse_handler]}
    if thread_id is not None:
        config["configurable"] = {"thread_id": thread_id}
    return config


async def ask_messages(agent, question: str, thread_id: str | None = None) -> list:
    """Run one question; return the whole conversation (tool calls and results included).

    With a checkpointer we send only the new message: the earlier ones are loaded from the
    checkpoint and add_messages appends the new one to them.
    """
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": question}]},
        config=run_config(thread_id),
    )
    return result["messages"]


async def ask(agent, question: str, thread_id: str | None = None) -> str:
    return (await ask_messages(agent, question, thread_id))[-1].content


async def running_agent() -> None:
    # One connection for the whole chat: the server process starts once (lifespan loads the
    # retriever once) and every tool call reuses it. Leaving the block closes stdin -> server exits.
    thread_id = input("Thread id (Enter = 'default'): ").strip() or "default"

    # The checkpointer opens the SQLite file once and closes it when the block ends.
    async with (
        Client(MCP_SERVER) as client,
        AsyncSqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer,
    ):
        tools = await load_tools(client)
        print(f"Tools from MCP: {[t.name for t in tools]}")
        agent = build_agent(tools, checkpointer)

        # Read the last saved state of this thread: empty for a new thread_id.
        state = await agent.aget_state(run_config(thread_id))
        history = state.values.get("messages", [])
        print(f"\nThread '{thread_id}': {len(history)} saved messages")
        if history:
            print(f"Last message: {history[-1].content[:200]}")

        print("\n=== SCIFACT AGENT (tools over MCP, with memory) ===")
        while True:
            # input() blocks; run it in a thread so the MCP session's event loop keeps running.
            user_input = await asyncio.to_thread(input, "\nClaim or question: ")
            if user_input.lower() in ["exit", "quit"]:
                break
            print("\n=== ANSWER ===")
            print(await ask(agent, user_input, thread_id))
    get_client().flush()


if __name__ == "__main__":
    asyncio.run(running_agent())
