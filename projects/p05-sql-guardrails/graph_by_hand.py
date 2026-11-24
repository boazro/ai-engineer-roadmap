"""p04 part 5: the same agent as rag_agent_v5.py, with the graph built by hand.

rag_agent_v5.py gets its graph from create_agent + middleware. Here we write that graph
ourselves with StateGraph, to see what create_agent and HumanInTheLoopMiddleware do for us.

Same tools, same prompt, same checkpointer and store, same CLI (imported from rag_agent_v5.py).
Only build_agent is replaced:

    START -> model --(tool calls?)--> human_review -> tools -> model ... --(no tool calls)--> END

    uv run --package p05-sql-guardrails python projects/p05-sql-guardrails/graph_by_hand.py
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, NotRequired, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_ollama import ChatOllama
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from langgraph.types import Command, interrupt
from rag_agent_v5 import (
    MODEL_NAME,
    Context,
    build_prompt,
    query_db,
    remember_fact,
    running_agent,
    send_report,
)

# Tools that need a human's OK before they run. Everything else runs straight away.
NEEDS_APPROVAL = {"send_report"}
DEFAULT_REJECTION = "The user rejected this tool call. Don't retry it unless they ask."


# --- State ------------------------------------------------------------------------------------


class State(TypedDict):
    # add_messages is the reducer: it appends new messages, and a message with an id that is
    # already in the list replaces the old one. human_review uses that to edit a tool call.
    messages: Annotated[list[AnyMessage], add_messages]
    # tool_call_id -> reason, for calls the human rejected. No reducer: each write replaces it.
    rejected: NotRequired[dict[str, str]]


def last_ai_message(state: State) -> AIMessage | None:
    last = state["messages"][-1]
    return last if isinstance(last, AIMessage) else None


# --- Graph ------------------------------------------------------------------------------------


def build_agent_by_hand(
    tools: list[BaseTool],
    checkpointer: BaseCheckpointSaver | None = None,
    store: BaseStore | None = None,
):
    # Same rule as build_agent: memory tools need a store, send_report needs a checkpointer.
    if store is not None:
        tools = [*tools, remember_fact]
    if checkpointer is not None:
        tools = [*tools, query_db, send_report]
    tool_names = [t.name for t in tools]
    # bind_tools sends the tools' schemas with every request, so the model can call them.
    model = ChatOllama(model=MODEL_NAME, temperature=0).bind_tools(tools)

    # Node 1: the model. Builds the system prompt (with the user's facts) and calls the LLM.
    async def call_model(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
        prompt = await build_prompt(tool_names, runtime.store, runtime.context)
        response = await model.ainvoke([SystemMessage(prompt), *state["messages"]])
        return {"messages": [response], "rejected": {}}

    # Node 2: the human. Pauses only if the model asked for a tool in NEEDS_APPROVAL.
    def human_review(state: State) -> dict[str, Any]:
        ai = last_ai_message(state)
        risky = [c for c in ai.tool_calls if c["name"] in NEEDS_APPROVAL] if ai else []
        if ai is None or not risky:
            return {}

        # interrupt() saves the state and stops the run. The value goes to the caller (the CLI
        # shows it). On Command(resume=answer) this node starts again from the top, and this
        # time interrupt() returns the answer. So code above this line runs twice: keep it pure.
        # Same request/answer shape as HumanInTheLoopMiddleware, so the CLI's review() fits both.
        answer = interrupt(
            {"action_requests": [{"name": c["name"], "args": c["args"]} for c in risky]}
        )
        decisions = dict(zip([c["id"] for c in risky], answer["decisions"], strict=True))

        calls, rejected = [], {}
        for call in ai.tool_calls:
            decision = decisions.get(call["id"], {"type": "approve"})
            if decision["type"] == "edit":
                call = {**call, "args": decision["edited_action"]["args"]}
            elif decision["type"] == "reject":
                rejected[call["id"]] = decision.get("message") or DEFAULT_REJECTION
            calls.append(call)
        # Same id as the model's message -> add_messages replaces it with the edited calls.
        return {"messages": [ai.model_copy(update={"tool_calls": calls})], "rejected": rejected}

    # Node 3: the tools. ToolNode runs every tool call of the last AI message, in parallel, and
    # injects ToolRuntime (store, context) into remember_fact. The wrapper skips rejected calls.
    async def skip_rejected(
        request: ToolCallRequest,
        execute: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command]],
    ) -> ToolMessage | Command:
        call = request.tool_call
        reason = request.state.get("rejected", {}).get(call["id"])
        if reason is not None:
            return ToolMessage(reason, tool_call_id=call["id"], name=call["name"], status="error")
        return await execute(request)

    tools_node = ToolNode(tools, awrap_tool_call=skip_rejected)

    # Edges: after the model, go to the tools (through review) or stop.
    def route_after_model(state: State) -> str:
        ai = last_ai_message(state)
        return "human_review" if ai is not None and ai.tool_calls else END

    graph = StateGraph(State, context_schema=Context)
    graph.add_node("model", call_model)
    graph.add_node("human_review", human_review)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", route_after_model, ["human_review", END])
    graph.add_edge("human_review", "tools")
    graph.add_edge("tools", "model")
    # No ModelCallLimitMiddleware here: LangGraph's recursion_limit (25 steps by default)
    # stops a loop instead, with a GraphRecursionError.
    return graph.compile(checkpointer=checkpointer, store=store)


if __name__ == "__main__":
    asyncio.run(running_agent(build=build_agent_by_hand))
