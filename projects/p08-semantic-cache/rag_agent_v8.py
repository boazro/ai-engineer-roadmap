"""p08 agent: p07's agent (rag_agent_v7.py). Part 1: copied forward unchanged (only the
Langfuse tags are now p08-api / p08-cli). Part 2: ask_cached() puts the semantic cache
(semantic_cache.py) in front of the agent. Part 3: the cache key also holds the model, the
prompt version, the tenant and the documents version (cache_scope()). Part 4: some runs
skip the cache or aren't stored (follow-ups, memory, side effects: see semantic_cache.py).
Part 7: ask_routed() picks the small or the large model per question (router.py).

What changed from rag_agent_v4.py:
- build_agent(with_reports=False) leaves out send_report. The API uses it: an HTTP caller has
  no way to approve a report yet, so the run would pause forever.
- MCP_SERVER passes our environment variables to the MCP server process (needed in Docker).
- Part 6: settings (model, Ollama address, checkpoint file) come from config.py.
server.py imports build_agent, ask and run_config from here; the chat CLI still works on its own.

What p04 added on top of rag_agent_v3.py:
- Part 1, short-term memory: a SQLite checkpointer saves the conversation state after every
  step, keyed by thread_id. Restart the program with the same thread_id and the conversation
  continues where it stopped.
- Part 2, long-term memory: a SQLite Store keeps facts about the user across all threads,
  under the namespace ("users", user_id, "facts"). The remember_fact tool writes there, and a
  dynamic-prompt middleware reads them into the system prompt before every model call.
- Part 3, human-in-the-loop: a "risky" send_report tool. HumanInTheLoopMiddleware pauses the
  run (interrupt) before it executes; the CLI asks approve / edit / reject and resumes with
  Command(resume=...). The pause is saved in the checkpoint, so it survives a restart.
- Part 4, streaming: the CLI uses astream with two stream modes, so you see each tool call
  and tool result as it happens ("updates") and the answer token by token ("messages").

Kept from v3: tools from the MCP server, create_agent, the model-call limit, Langfuse tracing.

    uv run --package p08-semantic-cache python projects/p08-semantic-cache/rag_agent_v8.py
"""

import asyncio
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
from config import settings
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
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
from langgraph.types import Command, Interrupt
from mcp import Client, StdioServerParameters
from mcp_tools import load_tools
from monitoring import CACHE_EVENTS, ROUTES
from redisvl.extensions.cache.llm import SemanticCache
from resilience import model_retry
from router import LARGE, route
from semantic_cache import (
    CacheScope,
    cached_answer,
    doc_version,
    make_cache,
    purge_stale_docs,
    short_hash,
    store_answer,
    turn_messages,
    why_bypass,
    why_not_store,
)

langfuse_handler = CallbackHandler()
log = structlog.get_logger()

HERE = os.path.dirname(os.path.abspath(__file__))

# The same thing as the "course-rag" entry in claude_desktop_config.json: how to start the server.
# sys.executable = this venv's python, so the server runs with the same packages.
# env: by default the MCP library gives the server process only a few safe variables (PATH,
# HOME, ...). Pass ours on, so settings like OLLAMA_HOST reach it too (p06: in Docker, Ollama
# isn't on localhost).
MCP_SERVER = StdioServerParameters(
    command=sys.executable,
    args=[os.path.join(HERE, "mcp_server.py")],
    env=dict(os.environ),
)

# Short-term memory lives in this file (git-ignored). One row per saved step, per thread_id.
CHECKPOINT_DB = settings.checkpoint_db
# Long-term memory: facts per user, shared by all of that user's threads (git-ignored).
MEMORY_DB = os.path.join(HERE, "memory.sqlite")
# Where send_report "sends" to: one markdown file per report (git-ignored). A stand-in for email.
REPORTS_DIR = os.path.join(HERE, "sent_reports")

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

# Added only when send_report is one of the agent's tools.
REPORT_PROMPT = """
If the user asks you to send a report, call send_report with the recipient, a short subject, and a body that summarizes the verdicts from this conversation with their [doc:ID] citations. A human approves every report before it is sent. If a report is rejected, don't send it again unless the user asks.
"""  # noqa: E501

# p08 part 3: a hash of every prompt template. Edit any of them and all cached answers stop
# matching (they were written under the old prompt).
PROMPT_VERSION = short_hash(SYSTEM_PROMPT + MEMORY_PROMPT + REPORT_PROMPT)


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
    tool_names = [getattr(t, "name", "") for t in request.tools]
    return await build_prompt(tool_names, request.runtime.store, request.runtime.context)


async def build_prompt(
    tool_names: list[str], store: BaseStore | None, context: Context | None
) -> str:
    """The system prompt for one model call. Shared with the hand-built graph (part 5)."""
    prompt = SYSTEM_PROMPT
    if "send_report" in tool_names:
        prompt += REPORT_PROMPT
    if store is None or context is None:
        return prompt
    items = await store.asearch(facts_namespace(context.user_id), limit=50)
    facts = "\n".join(f"- {item.value['fact']}" for item in items) or "(nothing yet)"
    return prompt + MEMORY_PROMPT.format(facts=facts)


# --- Human-in-the-loop ------------------------------------------------------------------------


@tool
def send_report(recipient: str, subject: str, body: str) -> str:
    """Send a report of the checked claims to someone. A human must approve it first.

    Args:
        recipient: Email address to send the report to.
        subject: A short subject line.
        body: The report text, with [doc:ID] citations.
    """
    # The "risky" action. Here it only writes a file; in production it would send an email.
    # It runs only after a human approved (or edited) the call: the middleware pauses before it.
    os.makedirs(REPORTS_DIR, exist_ok=True)
    path = os.path.join(REPORTS_DIR, f"{datetime.now():%Y%m%d-%H%M%S}.md")
    with open(path, "w") as f:
        f.write(f"To: {recipient}\nSubject: {subject}\n\n{body}\n")
    return f"Report sent to {recipient} (saved as {os.path.relpath(path, HERE)})."


# Pause before send_report; every other tool runs without asking.
hitl = HumanInTheLoopMiddleware(
    interrupt_on={"send_report": {"allowed_decisions": ["approve", "edit", "reject"]}},
    description_prefix="The agent wants to send a report",
)


# --- Agent ------------------------------------------------------------------------------------


def build_agent(
    tools: list[BaseTool],
    checkpointer: BaseCheckpointSaver | None = None,
    store: BaseStore | None = None,
    with_reports: bool = True,
    model: str | None = None,
):
    # The agent doesn't know these tools come from MCP: to it they are ordinary LangChain tools.
    # No checkpointer = stateless (what eval_mcp.py wants: every claim starts from zero).
    # No store = no remember_fact tool and no memory in the prompt.
    # No checkpointer = no send_report: a pause must be saved somewhere to be resumed.
    # with_reports=False (p06 API) = no send_report: the API has no way to approve it yet.
    middleware: list[AgentMiddleware[Any, Any]] = [
        prompt_with_memories,
        ModelCallLimitMiddleware(run_limit=10, exit_behavior="end"),
        # Part 10b: a model call that fails for a moment (network, 503) is tried again.
        model_retry(),
    ]
    if store is not None:
        tools = [*tools, remember_fact]
    if checkpointer is not None and with_reports:
        tools = [*tools, send_report]
        middleware.append(hitl)
    return create_agent(
        model=ChatOllama(
            # p08 part 7: model picks small or large; None = settings.ollama_model.
            model=model or settings.ollama_model,
            base_url=str(settings.ollama_host),
            temperature=0,
        ),
        tools=tools,
        middleware=middleware,
        checkpointer=checkpointer,
        store=store,
        context_schema=Context,
    )


def run_config(thread_id: str | None = None) -> RunnableConfig:
    """The per-run config. thread_id picks which saved conversation to continue."""
    # p06 part 13: labels on the Langfuse trace, so you can find it from a log line or a user's
    # report. session = the thread (Langfuse groups a conversation's traces under it), and the
    # request_id that server.py's middleware put in structlog's contextvars (None in the CLI).
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    # p08 part 5: a script can bind trace_tags (replay.py: ["p08-eval"]) so its runs are never
    # exported as production traffic.
    tags = structlog.contextvars.get_contextvars().get("trace_tags")
    config: RunnableConfig = {
        "callbacks": [langfuse_handler],
        "metadata": {
            "langfuse_trace_name": "chat",
            "langfuse_tags": tags or (["p08-api"] if request_id else ["p08-cli"]),
            "request_id": request_id,
        },
    }
    if thread_id is not None:
        config["configurable"] = {"thread_id": thread_id}
        config["metadata"]["langfuse_session_id"] = thread_id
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


def cache_scope(tenant: str, model: str | None = None) -> CacheScope:
    """p08 part 3: everything besides the question that this answer depends on."""
    return CacheScope(
        model=model or settings.ollama_model,
        prompt_version=PROMPT_VERSION,
        tenant=tenant,
        doc_version=doc_version(),
    )


def open_cache() -> SemanticCache | None:
    """The cache, or None when CACHE_ENABLED=false. Deletes answers built on old documents."""
    if not settings.cache_enabled:
        return None
    cache = make_cache()
    purged = purge_stale_docs(cache, doc_version())
    log.info("cache_ready", doc_version=doc_version(), purged_stale=purged)
    return cache


async def has_history(agent, thread_id: str | None) -> bool:
    """p08 part 4: does this thread already hold messages (so the question is a follow-up)?"""
    if thread_id is None or agent.checkpointer is None:
        return False
    state = await agent.aget_state(run_config(thread_id))
    return bool(state.values.get("messages"))


async def ask_cached(
    agent,
    cache: SemanticCache | None,
    question: str,
    tenant: str,
    thread_id: str | None = None,
    user_id: str | None = None,
    model: str | None = None,
) -> tuple[str, str]:
    """p08 part 2: ask(), with the semantic cache in front. Returns (answer, cache_status).

    cache_status: "hit" (agent skipped: no model call, no search), "miss" (agent ran),
    "bypass" (cache not used), or "off" (cache=None).
    Part 3: tenant = who is asking; only that tenant's cached answers can match.
    Part 4: a follow-up in a thread bypasses the cache; some answers aren't stored.
    """
    if cache is None:
        return await ask(agent, question, thread_id, user_id), "off"
    reason = why_bypass(question)
    if reason is None and await has_history(agent, thread_id):
        reason = "follow_up"
    if reason is not None:
        CACHE_EVENTS.labels(result=f"bypass_{reason}").inc()
        log.info("cache_bypass", reason=reason)
        return await ask(agent, question, thread_id, user_id), "bypass"

    scope = cache_scope(tenant, model)  # part 7: the routed model's own cached answers
    hit = await cached_answer(cache, question, scope)
    if hit is not None:
        CACHE_EVENTS.labels(result="hit").inc()
        log.info("cache_hit", distance=round(hit[1], 4))
        return hit[0], "hit"

    messages = await ask_messages(agent, question, thread_id, user_id)
    await maybe_store(cache, question, turn_messages(messages), scope)
    return messages[-1].text, "miss"


def pick_model(question: str) -> tuple[str, str]:
    """p08 part 7: (model name, reason). Router off = always the small model."""
    if not settings.router_enabled:
        return settings.ollama_model, "router_off"
    tier, reason = route(question)
    ROUTES.labels(tier=tier, reason=reason).inc()
    return (settings.ollama_model_large if tier == LARGE else settings.ollama_model), reason


async def ask_routed(
    agents: dict[str, Any],
    cache: SemanticCache | None,
    question: str,
    tenant: str,
    thread_id: str | None = None,
) -> tuple[str, str, str]:
    """p08 part 7: route, then ask_cached() on that model's agent. (answer, cache, model)."""
    model, reason = pick_model(question)
    log.info("routed", model=model, reason=reason)
    answer, cache_status = await ask_cached(
        agents[model], cache, question, tenant, thread_id=thread_id, model=model
    )
    return answer, cache_status, model


async def maybe_store(cache: SemanticCache, question: str, turn: list, scope: CacheScope) -> None:
    """Part 4: store this turn's answer only if the policy allows it."""
    reason = why_not_store(turn)
    if reason is not None:
        CACHE_EVENTS.labels(result=f"not_stored_{reason}").inc()
        log.info("cache_not_stored", reason=reason)
        return
    await store_answer(cache, question, turn[-1].text, scope)
    CACHE_EVENTS.labels(result="stored").inc()
    log.info("cache_stored")


async def read_line(text: str) -> str:
    # input() blocks; run it in a thread so the MCP session's event loop keeps running.
    return (await asyncio.to_thread(input, text)).strip()


async def review(pending: Interrupt) -> dict:
    """Show the paused tool call(s) to the human and collect one decision per call."""
    decisions = []
    for action in pending.value["action_requests"]:
        print(f"\n=== APPROVAL NEEDED: {action['name']} ===")
        for name, value in action["args"].items():
            print(f"{name}: {value}")
        choice = ""
        while choice not in ("a", "e", "r"):
            choice = (await read_line("\n[a]pprove / [e]dit / [r]eject: ")).lower()[:1]

        if choice == "a":
            decisions.append({"type": "approve"})
        elif choice == "e":
            # Same tool, new arguments. Enter keeps the model's value.
            args = dict(action["args"])
            for name, value in args.items():
                args[name] = await read_line(f"{name} [{value}]: ") or value
            decisions.append(
                {"type": "edit", "edited_action": {"name": action["name"], "args": args}}
            )
        else:
            # The tool does not run; the reason goes back to the model as the tool's result.
            reason = await read_line("Reason (optional): ")
            decisions.append({"type": "reject", **({"message": reason} if reason else {})})
    return {"decisions": decisions}


def short(value: Any, limit: int = 100) -> str:
    text = str(value).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "..."


def show_update(node: str, update: Any) -> None:
    """Print one step of the graph: the tool calls the model made, and what each tool returned."""
    if not isinstance(update, dict):  # middleware steps that changed nothing send None
        return
    for msg in update.get("messages", []):
        if node == "model":
            for call in getattr(msg, "tool_calls", []):
                print(f"\n[tool call] {call['name']}({short(call['args'])})", flush=True)
        elif node == "tools":
            print(f"[tool result] {msg.name}: {short(msg.content)}", flush=True)


async def run_turn(agent, run_input, thread_id: str, user_id: str) -> None:
    """Stream one turn to the screen, stopping for a human review at every interrupt.

    run_input is the new user message, or a Command(resume=...) that answers a pause.
    Two stream modes at once; each item comes as (mode, chunk):
    - "messages": the model's answer token by token, while it is being written.
    - "updates": after each graph step (node), what that step added to the state.
    """
    config, context = run_config(thread_id), Context(user_id=user_id)
    while True:
        pending = None
        async for mode, chunk in agent.astream(
            run_input, config=config, context=context, stream_mode=["messages", "updates"]
        ):
            if mode == "messages":
                token, meta = chunk
                # Only text from the model node. Tool-call chunks have no text; tool results
                # are shown by "updates" instead.
                if meta.get("langgraph_node") == "model" and token.text:
                    print(token.text, end="", flush=True)
            else:
                for node, update in chunk.items():
                    # A pause arrives as its own update. The state up to here is already in
                    # the checkpoint, so the program can stop now and resume later.
                    if node == "__interrupt__":
                        pending = update[0]
                    else:
                        show_update(node, update)
        print()
        if pending is None:
            return
        run_input = Command(resume=await review(pending))


async def running_agent(build=build_agent) -> None:
    """The chat CLI. build makes the agent: build_agent here, build_agent_by_hand in part 5."""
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
        agent = build(tools, checkpointer, store)
        print(f"Agent built by: {build.__name__}")

        # Read the last saved state of this thread: empty for a new thread_id.
        state = await agent.aget_state(run_config(thread_id))
        history = state.values.get("messages", [])
        print(f"\nThread '{thread_id}': {len(history)} saved messages")
        if history:
            last = history[-1]
            calls = [c["name"] for c in getattr(last, "tool_calls", [])]
            print(f"Last message: {last.content[:200] or f'(tool call: {calls})'}")

        # Long-term memory belongs to the user, not to the thread.
        facts = await store.asearch(facts_namespace(user_id), limit=50)
        print(f"User '{user_id}': {len(facts)} saved facts")
        for item in facts:
            print(f"  - {item.value['fact']}")

        # Did the last run stop in the middle of an approval? Then answer it first.
        if state.interrupts:
            print("\nThis thread was waiting for your approval when it stopped.")
            resume = Command(resume=await review(state.interrupts[0]))
            await run_turn(agent, resume, thread_id, user_id)

        # p08 part 2: the semantic cache. CACHE_ENABLED=false turns it off.
        # Part 3: in the CLI the tenant is the user id.
        cache, scope = open_cache(), cache_scope(user_id)
        print(f"Semantic cache: {'on' if cache else 'off'}")

        print("\n=== SCIFACT AGENT (tools over MCP, with memory and approvals) ===")
        while True:
            user_input = await read_line("\nClaim or question: ")
            if user_input.lower() in ["exit", "quit"]:
                break
            # Part 4: only the first question of a thread uses the cache; later ones are
            # follow-ups that depend on the conversation.
            bypass = why_bypass(user_input)
            if bypass is None and await has_history(agent, thread_id):
                bypass = "follow_up"
            use_cache = cache is not None and bypass is None
            if cache is not None and bypass is not None:
                print(f"[cache bypassed: {bypass}]")
            if cache is not None and use_cache:
                hit = await cached_answer(cache, user_input, scope)
                if hit is not None:
                    print(f"[cache hit, distance {hit[1]:.3f}]\n{hit[0]}")
                    continue
            message = {"messages": [{"role": "user", "content": user_input}]}
            await run_turn(agent, message, thread_id, user_id)
            if cache is not None and use_cache:
                # The answer the agent just streamed = the last messages in the thread.
                state = await agent.aget_state(run_config(thread_id))
                turn = turn_messages(state.values["messages"])
                if state.interrupts:
                    print("[not cached: waiting for approval]")
                elif reason := why_not_store(turn):
                    print(f"[not cached: {reason}]")
                else:
                    await store_answer(cache, user_input, turn[-1].text, scope)
    get_client().flush()


if __name__ == "__main__":
    asyncio.run(running_agent())
