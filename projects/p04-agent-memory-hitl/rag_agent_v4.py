"""p03 agent: the same LangGraph agent, but its tools now come from an MCP server.

What changed from rag_agent_v2.py:
- No retriever in this file. No PDF loading, Chroma, BM25 or reranker: the agent launches
  mcp_server.py over stdio and asks it for its tools (tools/list), exactly as Claude Desktop does.
- mcp_tools.py turns each MCP tool into a LangChain tool: name, description and input schema
  come from the server; calling it sends tools/call.
- The corpus is SciFact (scientific claims), the one the server exposes. The Aetheris manual and
  its eval.py stay in p02; p03 is measured on SciFact (eval_mcp.py, step 6).

Kept from v2: create_agent, the model-call limit, Langfuse tracing.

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


def build_agent(tools: list[BaseTool]):
    # The agent doesn't know these tools come from MCP: to it they are ordinary LangChain tools.
    return create_agent(
        model=ChatOllama(model=MODEL_NAME, temperature=0),
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=middleware,
    )


async def ask_messages(agent, question: str) -> list:
    """Run one question; return the whole conversation (tool calls and results included)."""
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"callbacks": [langfuse_handler]},
    )
    return result["messages"]


async def ask(agent, question: str) -> str:
    return (await ask_messages(agent, question))[-1].content


async def running_agent() -> None:
    # One connection for the whole chat: the server process starts once (lifespan loads the
    # retriever once) and every tool call reuses it. Leaving the block closes stdin -> server exits.
    async with Client(MCP_SERVER) as client:
        tools = await load_tools(client)
        print(f"Tools from MCP: {[t.name for t in tools]}")
        agent = build_agent(tools)

        print("\n=== SCIFACT AGENT (tools over MCP) ===")
        while True:
            # input() blocks; run it in a thread so the MCP session's event loop keeps running.
            user_input = await asyncio.to_thread(input, "\nClaim or question: ")
            if user_input.lower() in ["exit", "quit"]:
                break
            print("\n=== ANSWER ===")
            print(await ask(agent, user_input))
    get_client().flush()


if __name__ == "__main__":
    asyncio.run(running_agent())
