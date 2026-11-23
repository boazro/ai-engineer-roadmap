"""p04 agent: the p03 MCP agent, now with memory and (in later parts) human approval.

What changed from rag_agent_v3.py:
- Part 1, short-term memory: a SQLite checkpointer saves the conversation state after every
  step, keyed by thread_id. Restart the program with the same thread_id and the conversation
  continues where it stopped.
- Part 2, long-term memory: a SQLite Store keeps facts about the user across all threads,
  under the namespace ("users", user_id, "facts"). The remember_fact tool writes there, and a
  dynamic-prompt middleware reads them into the system prompt before every model call.

Kept from v3: tools from the MCP server, create_agent, the model-call limit, Langfuse tracing.

    uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/rag_agent_v4.py
"""

import asyncio
import os
import sys
import uuid
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    dynamic_prompt,
)
from langchain.tools import ToolRuntime, tool
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langchain_ollama import ChatOllama
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.base import BaseStore
from langgraph.store.sqlite.aio import AsyncSqliteStore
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
# Long-term memory: facts per user, shared by all of that user's threads (git-ignored).
MEMORY_DB = os.path.join(HERE, "memory.sqlite")

SYSTEM_PROMPT = """
You check scientific claims against research abstracts.
Always call search_papers before answering. If the first results don't cover the claim, search again with different words.
Answer only from the returned abstracts, in exactly this format:
VERDICT: <SUPPORT | CONTRADICT | NOT_ENOUGH_INFO>
EXPLANATION: <2-3 sentences. End every sentence with the abstract it uses, like [doc:12345].>
"""  # noqa: E501

# Added only when the agent has a Store, so the stateless eval keeps p03's exact prompt.
MEMORY_PROMPT = """
Exception: if the user's message is not a claim but tells you something lasting about themselves (their field, role, interests, or how they want answers), call remember_fact with one short sentence, then confirm in one line. Don't search and don't use the format above for that.
If the user asks what you know about them, answer from the facts below.

What you know about this user from earlier conversations:
{facts}
"""  # noqa: E501


# --- Long-term memory -------------------------------------------------------------------------


@dataclass
class Context:
    """Per-run data that is not part of the conversation. Tools and middleware read it."""

    user_id: str


def facts_namespace(user_id: str) -> tuple[str, ...]:
    # A namespace is like a folder path. One folder per user keeps users' memories apart.
    return ("users", user_id, "facts")


@tool
async def remember_fact(fact: str, runtime: ToolRuntime[Context]) -> str:
    """Save a lasting fact about the user for future conversations.

    Use it for the user's field, role, interests or answer preferences, not for claims.

    Args:
        fact: One short sentence, e.g. "The user is an oncologist."
    """
    # runtime is injected by LangGraph and hidden from the model: it sees only `fact`.
    assert runtime.store is not None
    await runtime.store.aput(
        facts_namespace(runtime.context.user_id),
        key=str(uuid.uuid4()),
        value={"fact": fact},
    )
    return f"Saved: {fact}"


@dynamic_prompt
async def prompt_with_memories(request: ModelRequest[Context]) -> str:
    """Runs before every model call: system prompt = base prompt + this user's saved facts."""
    store, context = request.runtime.store, request.runtime.context
    if store is None or context is None:
        return SYSTEM_PROMPT
    items = await store.asearch(facts_namespace(context.user_id), limit=50)
    facts = "\n".join(f"- {item.value['fact']}" for item in items) or "(nothing yet)"
    return SYSTEM_PROMPT + MEMORY_PROMPT.format(facts=facts)


# --- Agent ------------------------------------------------------------------------------------


def build_agent(
    tools: list[BaseTool],
    checkpointer: BaseCheckpointSaver | None = None,
    store: BaseStore | None = None,
):
    # The agent doesn't know these tools come from MCP: to it they are ordinary LangChain tools.
    # No checkpointer = stateless (what eval_mcp.py wants: every claim starts from zero).
    # No store = no remember_fact tool and no memory in the prompt.
    if store is not None:
        tools = [*tools, remember_fact]
    middleware: list[AgentMiddleware[Any, Any]] = [
        prompt_with_memories,
        ModelCallLimitMiddleware(run_limit=10, exit_behavior="end"),
    ]
    return create_agent(
        model=ChatOllama(model=MODEL_NAME, temperature=0),
        tools=tools,
        middleware=middleware,
        checkpointer=checkpointer,
        store=store,
        context_schema=Context,
    )


def run_config(thread_id: str | None = None) -> RunnableConfig:
    """The per-run config. thread_id picks which saved conversation to continue."""
    config: RunnableConfig = {"callbacks": [langfuse_handler]}
    if thread_id is not None:
        config["configurable"] = {"thread_id": thread_id}
    return config


async def ask_messages(
    agent, question: str, thread_id: str | None = None, user_id: str | None = None
) -> list:
    """Run one question; return the whole conversation (tool calls and results included).

    With a checkpointer we send only the new message: the earlier ones are loaded from the
    checkpoint and add_messages appends the new one to them.
    """
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": question}]},
        config=run_config(thread_id),
        context=Context(user_id=user_id) if user_id else None,
    )
    return result["messages"]


async def ask(
    agent, question: str, thread_id: str | None = None, user_id: str | None = None
) -> str:
    return (await ask_messages(agent, question, thread_id, user_id))[-1].content


async def running_agent() -> None:
    user_id = input("User id (Enter = 'default-user'): ").strip() or "default-user"
    thread_id = input("Thread id (Enter = 'default'): ").strip() or "default"

    # One connection for the whole chat: the server process starts once (lifespan loads the
    # retriever once) and every tool call reuses it. Leaving the block closes stdin -> server exits.
    # The checkpointer and the store each open their SQLite file once and close it at the end.
    async with (
        Client(MCP_SERVER) as client,
        AsyncSqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer,
        AsyncSqliteStore.from_conn_string(MEMORY_DB) as store,
    ):
        await store.setup()  # creates the tables on first use
        tools = await load_tools(client)
        print(f"Tools from MCP: {[t.name for t in tools]}")
        agent = build_agent(tools, checkpointer, store)

        # Read the last saved state of this thread: empty for a new thread_id.
        state = await agent.aget_state(run_config(thread_id))
        history = state.values.get("messages", [])
        print(f"\nThread '{thread_id}': {len(history)} saved messages")
        if history:
            print(f"Last message: {history[-1].content[:200]}")

        # Long-term memory belongs to the user, not to the thread.
        facts = await store.asearch(facts_namespace(user_id), limit=50)
        print(f"User '{user_id}': {len(facts)} saved facts")
        for item in facts:
            print(f"  - {item.value['fact']}")

        print("\n=== SCIFACT AGENT (tools over MCP, with memory) ===")
        while True:
            # input() blocks; run it in a thread so the MCP session's event loop keeps running.
            user_input = await asyncio.to_thread(input, "\nClaim or question: ")
            if user_input.lower() in ["exit", "quit"]:
                break
            print("\n=== ANSWER ===")
            print(await ask(agent, user_input, thread_id, user_id))
    get_client().flush()


if __name__ == "__main__":
    asyncio.run(running_agent())
