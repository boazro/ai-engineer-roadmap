# Project 10: Agent design patterns

**Status:** 🟡 Setup. Pick a topic below to start.

**Goal:** Learn the common ways to wire an LLM into an app, and know when to pick each one.

**Builds on:** p04 (`graph_by_hand.py`, HITL), p05 (`sql_agent.py`, Chinook DB). Source: [docs/further-topics.md](../../docs/further-topics.md), section 1.

**Done when:** the chosen topic is built in small parts and its results table is filled in.

## Main idea

Two ways to use tools:

- **LLM-orchestrated:** the model runs a loop and picks which tool to call next (what `create_agent` does in p00–p05).
- **App-orchestrated:** your code owns the flow; the model is one step that returns structured output (JSON checked by Pydantic).

Most other patterns sit somewhere between these two.

## Topics to choose from

Each topic is small and runs locally with Ollama ($0). "Easy way to learn" = the shortest path to understanding it.

| # | Topic | What it is | Easy way to learn | Reuses |
|---|---|---|---|---|
| 1 | **App- vs LLM-orchestrated** ⭐ | Same task built both ways, then compared | Solve one Chinook question both ways; compare in a table: tool calls, tokens, latency, test ease, audit, recovery | p05 `sql_agent.py`, `sql_tool.py` |
| 2 | Structured output | Model returns JSON that matches a Pydantic class | One script: `with_structured_output(MyModel)`; feed it a bad answer and watch validation fail and retry | p05 Ollama setup |
| 3 | Router | One cheap LLM call picks which path or tool handles the request | Classify 10 questions into `sql` / `docs` / `chitchat`; print a confusion table | p02 RAG, p05 SQL |
| 4 | Prompt chaining | Fixed steps: output of step 1 is input to step 2, with a check between | 3-step chain: question → SQL plan → SQL → plain-English answer; add a gate that stops on a bad plan | p05 |
| 5 | Plan-and-execute | Model writes a plan first, code runs each step | Ask a 2-part question; print the plan, then each step's result | p04 `graph_by_hand.py` |
| 6 | Reflection (evaluator-optimizer) | A second call critiques the answer; retry until it passes | Answer → critique → fix, max 2 rounds; count how often the fix helps | p07 judge |
| 7 | Parallel fan-out | Run several calls at once, then merge or vote | Ask the same question 3 times, majority vote; compare accuracy and time vs one call | p07 dataset |
| 8 | Supervisor (multi-agent) | One agent hands work to specialist agents | Supervisor + SQL agent + docs agent; trace who did what in Langfuse | p01 traces, p02, p05 |
| 9 | Human-in-the-loop checkpoints | Pause before a risky step for approval | Already done in p04; reread it and add one approval to topic 1 or 4 | p04 |

⭐ Recommended first: topic 1 is the core of this section of further-topics.md, and topics 2–9 are easier to judge once you have seen both ends.

Short reading for all topics (free): Anthropic, *Building effective agents*; LangGraph docs, *Workflows and agents*.

## Parts

Filled in after a topic is picked. Each part is one short script or change, committed on its own.

- [ ] Part 1: _tbd_

## Run

```bash
uv run --package p10-agent-design-patterns python projects/p10-agent-design-patterns/<script>.py
```

## Results

| Metric | Value | Notes |
|---|---|---|
| _tbd_ | | |
