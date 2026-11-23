# Project 4: Agent orchestration with tools, memory, and human-in-the-loop

**Goal:** Turn the RAG agent into an agent with short- and long-term memory and approval before risky actions.

**Builds on:** p03

**Done when:** the agent resumes after a restart mid-approval and remembers earlier conversations.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p03-mcp-server/*.py projects/p03-mcp-server/scifact_golden.json projects/p04-agent-memory-hitl/
mv projects/p04-agent-memory-hitl/rag_agent_v3.py projects/p04-agent-memory-hitl/rag_agent_v4.py
```

## Run

```bash
uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/rag_agent_v4.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
