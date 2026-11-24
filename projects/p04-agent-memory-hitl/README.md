# Project 4: Agent orchestration with tools, memory, and human-in-the-loop

**Goal:** Turn the RAG agent into an agent with short- and long-term memory and approval before risky actions.

**Builds on:** p03

**Done when:** the agent resumes after a restart mid-approval and remembers earlier conversations.

## TL;DR

**Done.** Stop the program at the approval prompt, start it again with the same `thread_id`, and it asks for the same approval and continues from there. Facts saved in one conversation show up in every new conversation of the same user, and never for another user. The memory and approval features are off in the eval, and there the agent still scores like p03 (verdict accuracy 0.42, and all 50 replies identical word for word). Building the same graph by hand takes ~61 lines instead of ~26 with `create_agent` + middleware, and behaves the same.

## Summary

p04 takes p03's MCP agent and adds what a real assistant needs: it remembers, it asks before a risky action, and it shows its work while it runs. Built in five small parts, each one committed and tested on its own:

| Part | What it adds | How |
|---|---|---|
| 1. Short-term memory | The conversation survives a restart | `AsyncSqliteSaver` checkpointer + `thread_id` |
| 2. Long-term memory | Facts about the user, shared by all their threads | `AsyncSqliteStore`, namespace `("users", user_id, "facts")`, `remember_fact` tool, `dynamic_prompt` middleware |
| 3. Human-in-the-loop | Approve / edit / reject before `send_report` runs | `HumanInTheLoopMiddleware`, `interrupt`, `Command(resume=...)` |
| 4. Streaming | Tool calls, tool results and answer tokens as they happen | `astream(stream_mode=["messages", "updates"])` |
| 5. Graph by hand | The same agent without `create_agent` | `StateGraph`, `add_messages`, `interrupt()`, `ToolNode` |

Key lessons:

- **Two kinds of memory, two keys.** The checkpointer saves a whole conversation, keyed by `thread_id` (in `config`). The Store saves chosen facts, keyed by `user_id` (in `context`), across all threads.
- **A pause is just a saved checkpoint.** `interrupt()` stores the state and stops. Nothing waits in memory, so the program can exit and resume hours later. That's why approval needs a checkpointer: without one, `send_report` isn't added at all.
- **On resume, the node runs again from the top.** In the hand-built graph, code before `interrupt()` runs twice, so it must have no side effects.
- **`add_messages` replaces by id.** That's how an edited tool call replaces the model's original one in the hand-built graph. Plain list concatenation (`operator.add`, from the course code) can't do that.
- **Async all the way.** The agent is async (MCP client), so it needs the async savers: `AsyncSqliteSaver` / `AsyncSqliteStore`, and async tools that call `store.aput`.
- **Keep the eval stateless.** No checkpointer and no store means no memory tools, no `send_report`, and exactly p03's prompt. So the eval is a clean regression check.
- **The middleware hides real work.** The interrupt payload, edit and reject handling, the "a human changed this call" note, and the model-call limit are all things you write yourself without `create_agent`.
- **llama3.2 is the weak link.** It saves only one fact per message, sometimes calls a tool with a wrong argument name, and once wrote a tool call as plain text instead of calling it. The tool errors went back to the model without crashing, but the agent's quality is limited by the 3B model.

Files:

| File | What it does |
|---|---|
| `rag_agent_v4.py` | The agent (`create_agent` + middleware) and the chat CLI: memory, approvals, streaming. |
| `graph_by_hand.py` | The same agent as a hand-written `StateGraph`, run with the same CLI. |
| `eval_mcp.py` | p03's eval, now also a regression check against p03, for both builders. |
| `mcp_server.py`, `mcp_tools.py`, `metrics.py`, `citation.py`, `eval_retrieval.py`, `load_scifact.py`, `try_server.py` | From p03, unchanged except run commands. |

Local files (git-ignored): `checkpoints.sqlite` (conversations), `memory.sqlite` (user facts), `sent_reports/` (one markdown file per "sent" report, a stand-in for email).

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p03-mcp-server/*.py projects/p03-mcp-server/scifact_golden.json projects/p04-agent-memory-hitl/
mv projects/p04-agent-memory-hitl/rag_agent_v3.py projects/p04-agent-memory-hitl/rag_agent_v4.py
```

## Run

```bash
uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/rag_agent_v4.py    # create_agent version
uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/graph_by_hand.py   # same agent, graph by hand
```

It asks for a user id and a thread id. Same thread id = continue that conversation. Same user id = same saved facts. Try:

1. `Remember that I work in cardiology.` → `[tool call] remember_fact(...)`
2. `Aspirin reduces the risk of heart attacks.` → `search_papers`, then a streamed VERDICT
3. `Send a report of this check to alice@example.com` → the approval prompt. Quit here (Ctrl+C), start again with the same ids, and it asks again.
4. New thread id, same user id: `What do you know about me?`

The SciFact data and `chroma_db/` are copied from p03 (git-ignored). In a worktree, link `data/local` to the main checkout's copy, as in p03.

## Notes

### `create_agent(checkpointer=...)`: short-term memory

- **What it does:** saves the agent's state (its `messages`) after every node, keyed by `thread_id` (`config={"configurable": {"thread_id": ...}}`).
- **Nodes:** `create_agent` builds `model → tools → model → …`. One question gives several checkpoints: your message, the model's tool call, the tool results, the final answer.
- **On each call:** it loads the thread's last state, and `add_messages` appends the new message. Send only the new message, not the whole history.
- **Without it:** every call starts from zero (what `eval_mcp.py` wants).
- **What it enables:** follow-up questions, resuming after a restart or crash, `interrupt()` for human approval, and rewinding to an earlier checkpoint (`get_state_history`).
- **Kinds:** `InMemorySaver` (tests), `SqliteSaver` / `AsyncSqliteSaver` (local, used here), `PostgresSaver` (production).
- **Scope:** one thread only. Memory across conversations is the `Store` (part 2).

## Results

### Done-when check (llama3.2, by hand in the CLI)

| Test | `create_agent` | By hand |
|---|---|---|
| Same thread after a restart: earlier messages loaded, follow-up answered | ✅ | ✅ |
| Fact saved in thread A, known in new thread B (new process) | ✅ | ✅ |
| Another user sees none of those facts | ✅ | ✅ |
| Process killed at the approval prompt, restarted: same approval asked, then the report is sent | ✅ | ✅ |
| Approve → report sent to alice | ✅ | ✅ |
| Edit (recipient → bob) → report sent to bob only | ✅ | ✅ |
| Reject → nothing sent, reason returned to the model | ✅ | ✅ |

Approve / edit / reject were also checked with a fixed script (decisions sent straight in), for both builders. Same result: one file to alice, one to bob, none on reject.

### Regression: memory off, same 50 claims as p03

```bash
uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/eval_mcp.py agent agent_by_hand   # ~15 min
```

| Metric | p03 agent | p04 `create_agent` | p04 by hand |
|---|---|---|---|
| Verdict accuracy | 0.42 | 0.42 | 0.42 |
| Replies with ≥1 citation | 0.94 | 0.94 | 0.94 |
| Fabricated citation rate | 0.00 | 0.00 | 0.00 |
| Citation precision | 0.54 | 0.54 | 0.54 |
| Citation recall | 0.68 | 0.68 | 0.68 |
| Searches per claim | 1.0 | 1.0 | 1.0 |
| s / claim (p50) | 8.4 | 8.5 | 8.6 |

**All 50 replies are identical, word for word, in all three columns.** With no checkpointer and no store, p04 sends exactly p03's prompt and tools, and at temperature 0 the model gives the same answers. The hand-built graph sends the same request as `create_agent`, so it matches too. The new features add nothing to the eval path, and the ~0.1 s difference is run-to-run noise.

Accuracy is still p03's 0.42. p04 added features, not quality. The weak spot is unchanged: NOT_ENOUGH_INFO is right only 1 time in 20.

### Streaming

One claim: the first answer token arrives at 7.4 s and the last at 10.0 s, in 131 pieces. Before the first token, the screen already shows `[tool call] search_papers` and `[tool result]`, so you're never waiting at a blank screen.

### `create_agent` vs graph by hand

| | `create_agent` + middleware | `StateGraph` by hand |
|---|---|---|
| Code (no comments) | ~26 lines | ~61 lines |
| Behavior in tests and eval | same | same |
| Limit on model calls | `ModelCallLimitMiddleware` (10) | only `recursion_limit` (25 steps) |
| After an edit, the model sees | its original call + a "a human changed this call" note | the edited call, as if it wrote it |
| Rejection message | the middleware's standard text | the reviewer's reason as is |

Ideas not tried: `SummarizationMiddleware` for long threads, `PostgresSaver` / `PostgresStore` (p06), avoiding duplicate facts (the same fact was saved twice), semantic search over facts (Store `index=`) instead of loading all of them, and `qwen3:8b` for more reliable tool calls.
