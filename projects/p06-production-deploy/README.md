# Project 6: Production, deploying the agent

**Goal:** Ship the agent: FastAPI + Docker, managed state, CI/CD with evals as a gate, public URL.

**Builds on:** p04, p05

**Done when:** a public URL, auto-deploy on main behind evals, and real user traces.

## Status

| Part | What | Prevents |
|---|---|---|
| 1 ✅ | Hello-world FastAPI server (`server.py`) | Debugging the agent and the web layer at the same time |

## Start

The agent comes from p04 (`rag_agent_v4.py` → `rag_agent_v6.py`), the last project with the full agent, plus the guarded `query_db` from p05. It gets copied in when the server first needs it.

## Run

```bash
uv run --package p06-production-deploy uvicorn server:app --app-dir projects/p06-production-deploy --reload
curl http://localhost:8000/
```

Open http://localhost:8000/docs to see and try every endpoint in the browser.

## Part 1: hello world

`server.py` is a FastAPI app with one route: `GET /` returns `{"message": "hello world"}`. `uvicorn` is the program that listens on port 8000 and hands each HTTP request to the app.

| Request | Result |
|---|---|
| `curl http://localhost:8000/` | ✅ `{"message":"hello world"}` |
| `GET /docs` | ✅ 200, auto-generated API page |

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
