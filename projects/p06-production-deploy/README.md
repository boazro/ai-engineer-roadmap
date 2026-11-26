# Project 6: Production, deploying the agent

**Goal:** Ship the agent: FastAPI + Docker, managed state, CI/CD with evals as a gate, public URL.

**Builds on:** p04, p05

**Done when:** a public URL, auto-deploy on main behind evals, and real user traces.

## Status

| Part | What | Prevents |
|---|---|---|
| 1 ✅ | Hello-world FastAPI server (`server.py`) | Debugging the agent and the web layer at the same time |
| 2 ✅ | `POST /chat`: the p04 agent behind the server | (the feature itself) |
| 3 ✅ | `thread_id` memory + `POST /chat/stream` (SSE) | Forgetting the conversation; a blank screen for 15 s |

## Start

The agent comes from p04, the last project with the full agent. Only the files the agent needs to run are copied; the eval files come later, with CI.

```bash
cp projects/p04-agent-memory-hitl/rag_agent_v4.py projects/p06-production-deploy/rag_agent_v6.py
cp projects/p04-agent-memory-hitl/{mcp_server,mcp_tools,eval_retrieval,metrics,load_scifact}.py \
   projects/p04-agent-memory-hitl/scifact_golden.json projects/p06-production-deploy/
```

## Run

```bash
uv run --package p06-production-deploy python projects/p06-production-deploy/load_scifact.py   # once: builds chroma_db
uv run --package p06-production-deploy uvicorn server:app --app-dir projects/p06-production-deploy --reload
curl http://localhost:8000/
curl -X POST http://localhost:8000/chat -H 'Content-Type: application/json' \
     -d '{"question": "Aspirin reduces the risk of colorectal cancer."}'
# continue the same conversation: send back the thread_id from the last answer
curl -X POST http://localhost:8000/chat -H 'Content-Type: application/json' \
     -d '{"question": "Which claims have I asked about?", "thread_id": "<thread_id>"}'
# streaming (-N = print each event as it arrives)
curl -N -X POST http://localhost:8000/chat/stream -H 'Content-Type: application/json' \
     -d '{"question": "Vitamin D prevents fractures."}'
```

Open http://localhost:8000/docs to see and try every endpoint in the browser.

## Part 1: hello world

`server.py` is a FastAPI app with one route: `GET /` returns `{"message": "hello world"}`. `uvicorn` is the program that listens on port 8000 and hands each HTTP request to the app.

| Request | Result |
|---|---|
| `curl http://localhost:8000/` | ✅ `{"message":"hello world"}` |
| `GET /docs` | ✅ 200, auto-generated API page |

## Part 2: the agent behind `POST /chat`

`server.py` imports `build_agent` and `ask` from `rag_agent_v6.py` (p04's agent, unchanged). A **lifespan** starts the MCP server and builds the agent once, when the server starts. `POST /chat` takes `{"question": ...}` and returns `{"answer": ...}`.

The agent is **stateless** for now (no checkpointer, no store), so it has no memory between requests and no `send_report`. Memory comes back with `thread_id` in a later part.

| Request | Result |
|---|---|
| Startup | ~10 s (MCP server, BM25 index, reranker), once |
| `POST /chat` "Aspirin reduces the risk of colorectal cancer." | ✅ `VERDICT: SUPPORT` with `[doc:…]` citations, ~16 s |
| `POST /chat` with `{"text": "hi"}` | ✅ 422, "question: Field required"; our code never ran |

## Part 3: memory per conversation, and streaming

The lifespan now opens p04's SQLite checkpointer (`checkpoints.sqlite`, git-ignored), so each `thread_id` keeps its conversation. A request without `thread_id` gets a new one, returned in the answer. `build_agent(..., with_reports=False)` leaves out `send_report`: the API can't approve it yet. Long-term memory (the Store, keyed by `user_id`) waits for the API key, so a caller can't read another user's facts.

`POST /chat/stream` sends Server-Sent Events: first `{"thread_id": ...}`, then `{"token": ...}` per token, then `[DONE]`.

| Request | Result |
|---|---|
| Claim, then "Which claims have I asked about?" in the **same** thread | ✅ lists the aspirin claim (12 messages saved in the thread) |
| Same question in a **new** thread | ✅ knows nothing |
| `POST /chat/stream` | ✅ `data: {"thread_id": …}`, `data: {"token": "VER"}`, `{"token": "D"}`, … |

llama3.2 also listed "…in women" as a second claim: that was one of its own search queries, not something the user asked.

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
