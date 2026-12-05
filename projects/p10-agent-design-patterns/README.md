# Project 10: Agent design patterns

**Status:** ✅ Topic 1 (App- vs LLM-orchestrated) and topic 3 (router) done. Other topics open for later.

## TL;DR

Same text-to-SQL task built both ways. Both 18/18 right. Code-driven (app-orchestrated): 2 LLM calls, ~3.7x fewer tokens, ~1.7x faster, easy to unit test. Model-driven (LLM-orchestrated): handles cases nobody planned for (DB down, off-topic) better. Default to app-orchestrated for known tasks; use an agent loop only where the steps can't be known ahead.

Topic 3: a router (one ~105-token structured call) in front of the handlers kept all 8 non-DB messages out of SQL and cut average tokens ~40%, with the same 6/6 DB accuracy. Without it, the SQL pipeline stated unchecked health claims as fact.

**Goal:** Learn the common ways to wire an LLM into an app, and know when to pick each one.

**Builds on:** p04 (`graph_by_hand.py`, HITL), p05 (`sql_agent.py`, Chinook DB). Source: [docs/further-topics.md](../../docs/further-topics.md), section 1.

**Done when:** the chosen topic is built in small parts and its results table is filled in. ✅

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

## Parts (topic 1)

Same task both ways: answer a question about the Chinook music store (from p05) with SQL.

| Part | What | Prevents |
|---|---|---|
| 1 ✅ | `llm_orchestrated.py`: the model gets 2 tools and runs the loop | Comparing against a guess instead of a working baseline |
| 2 ✅ | `structured.py`, structured output: a Pydantic class the model must fill | Parsing free text and failing on fences or chatter |
| 3 ✅ | `app_orchestrated.py`: our code runs fixed steps, the model writes the SQL | The model skipping steps or looping |
| 4 ✅ | `compare.py`: both on the same questions: right answers, LLM calls, tokens, time | Picking a pattern by taste |
| 5 ✅ | Tests with a fake model, and failure cases (bad SQL, DB down) | Not knowing which version is easier to test and recover |
| 6 ✅ | Pros and cons table, and when to use each | Forgetting the lesson |

Shared files: `db.py` (schema, guard, run query; slimmed from p05 `sql_tool.py`), `sql_guard.py` (copied from p05), `questions.py` (6 questions with answers checked in the DB).

### Part 1: LLM-orchestrated baseline

The model gets `get_schema` and `run_sql` and decides the order itself. 6 questions, qwen3:8b, thinking off.

| Result | Value |
|---|---|
| Right answers | 6/6 |
| LLM calls per question | 3 (one question: 4) |
| Tokens per question | ~1,350 (one: 1,680) |
| Time per question | ~5 s (first: 11 s, model loading) |

What the model chose: 5 times schema → SQL → answer. Once ("How many customers?") it skipped the schema, guessed the table `customers`, got an error, then read the schema and fixed it. That shows the good side (it recovers by itself) and the bad side (you can't know the path ahead, so cost and tests are harder to plan).

### Part 2: structured output

`structured.py`: the model must return a `SqlQuery` (Pydantic: `sql` and `tables`) instead of free text. `with_structured_output()` sends the JSON schema to Ollama, which only lets the model produce JSON that fits it. No regex to strip ```` ```sql ```` fences, as p05 needed.

| Result | Value |
|---|---|
| Right rows | 6/6 |
| LLM calls per question | 1 (just the SQL; no answer sentence yet) |
| Time | 17 s for all 6 (~3 s each) |

`tables` is an extra field we get for free: code can log it or check it (the script warns if a table isn't in the DB). Part 3 builds the full pipeline on top of `write_sql()`.

### Part 3: app-orchestrated

`app_orchestrated.py`: fixed steps in our code: `write_sql()` (part 2) → `run_query()` → if error, retry once with the error → `answer()` writes one sentence from the rows. If both tries fail, a fixed "Sorry" reply, with no extra call.

| Result | LLM-orchestrated (part 1) | App-orchestrated |
|---|---|---|
| Right answers | 6/6 | 6/6 |
| LLM calls per question | 3 (once 4) | 2 |
| Tokens per question | ~1,350 | ~380 |
| Time per question | ~5 s | ~3 s |

~3.5x fewer tokens: each agent call re-sends the tool definitions and the whole conversation; here each call gets only what its step needs (schema ~265 tokens, rows ~45). The retry never fired on these 6 questions; part 5 forces failures to test it.

### Part 4: side-by-side comparison

`compare.py`: both versions, 6 questions × 3 rounds, same model, one warm-up call first. Saved to `results/compare.md`.

| Version | Right | LLM calls avg (min-max) | Tokens avg | Time avg |
|---|---|---|---|---|
| LLM-orchestrated | 18/18 | 3.2 (3-4) | 1,407 | 5.0 s |
| App-orchestrated | 18/18 | 2.0 (2-2) | 377 | 2.9 s |

Same accuracy; the app version uses ~3.7x fewer tokens and is ~1.7x faster. At temperature 0 the agent took the same path every round (the customers question always took 4 calls), so its path is repeatable per question but you can't know it ahead.

### Part 5: testing and failures

`tests/test_patterns.py` (no Ollama or DB, 4 tests, 0.7 s):

| Version | How to test it | What the test proves |
|---|---|---|
| App | Replace `write_sql`, `run_query`, `answer` with plain functions | Our logic: happy path = 2 calls, retry gets the error, gives up after 2 tries |
| Agent | Script every model turn as `AIMessage`s, tool call ids included, with a fake model | Only that the loop runs the script; the model's real choices are untested |

`failures.py` (live, qwen3:8b):

| Case | LLM-orchestrated | App-orchestrated |
|---|---|---|
| DB down | 1 try, then "The database connection is down." | 2 tries, then "Sorry, I couldn't answer that." |
| "What is the weather in Paris?" | No query; says the DB has no weather data | Forced to write SQL: `SELECT 'No weather data available'` |

The agent handles the unplanned cases better: it can stop and explain. The app only does what its code planned; the model had no way to say "not a DB question", so it bent SQL into an answer. Fix for the app: add a field such as `can_answer: bool` to `SqlQuery` and a branch in code.

### Part 6: pros and cons

| | LLM-orchestrated (agent loop) | App-orchestrated (workflow) |
|---|---|---|
| Cost | ❌ 3-4 calls, ~1,400 tokens: each call re-sends tools and history | ✅ 2 calls, ~380 tokens |
| Speed | ❌ ~5 s | ✅ ~2.9 s |
| Predictable | ❌ path known only after the run | ✅ same steps every time |
| Testing | ❌ must script every model turn; tests the loop, not the choices | ✅ swap functions, test our own logic |
| Audit | 🟡 read the message history | ✅ each step is a line of code; structured fields (`tables`) can be logged |
| Recovery | ✅ reads errors and adapts (wrong table, DB down) | 🟡 only the retries we wrote (`MAX_TRIES`) |
| Unplanned input | ✅ can stop and explain ("no weather table") | ❌ forced down the planned path (`SELECT 'No weather data'`) |
| HITL | 🟡 needs `interrupt()` inside a tool (p04, p05) | ✅ a plain `if` before the risky step |

**When to use which**

- **App-orchestrated:** the steps are known (text-to-SQL, extract → validate → save, RAG answer). Most production features.
- **LLM-orchestrated:** the steps depend on what the model finds (research, debugging, many tools, open questions).
- **Mix (common in practice):** code owns the outer flow; let the model choose only inside one step, and give it a way out in the schema (`can_answer: bool`) so it isn't forced down the wrong path.

## Parts (topic 3: router)

One cheap structured-output call decides where a message goes: `sql` (music store data), `docs` (a science or health claim, the SciFact corpus from p02) or `chitchat`.

| Part | What | Prevents |
|---|---|---|
| 1 ✅ | `router.py`: one call returns a `Route`; 12 hand-labelled messages and a confusion table | Trusting the router without measuring it |
| 2 ✅ | `assistant.py`, wire the routes: `sql` → topic 1's `app_orchestrated.ask`, `docs` → a fixed reply (p02's SciFact index isn't built here), `chitchat` → a direct reply | Off-topic messages forced into SQL (topic 1, part 5) |
| 3 ✅ | `compare_router.py`, compare with "everything goes to SQL": right answers, LLM calls, tokens | Adding a step without knowing what it costs |
| 4 ✅ | Short pros and cons | Forgetting the lesson |

### Part 1: the router

`router.py`: `Route` has one field, `route: Literal["sql", "docs", "chitchat"]`, so the model can only return one of the three. 12 hand-labelled messages, 4 per route; the last in each group is a trap (music words in a health claim, a joke about drummers, "weather in Paris").

| Result | Value |
|---|---|
| Right | 12/12 |
| Tokens per call | ~105 (vs ~380 for one SQL answer) |
| LLM calls | 1 per message |

| want \ got | sql | docs | chitchat |
|---|---|---|---|
| sql | 4 | 0 | 0 |
| docs | 0 | 4 | 0 |
| chitchat | 0 | 0 | 4 |

The router costs about a quarter of one SQL answer. 12/12 on a small hand-picked set says the routes are clear, not that the router is perfect; part 3 runs it on more messages.

### Part 2: wiring the routes

`assistant.py`: `route()` first, then a `match` on the result: `sql` → topic 1's `app_orchestrated.ask`, `docs` → a fixed reply (no call; p02's SciFact index isn't built in this folder), `chitchat` → one short model reply. Same 12 messages as part 1.

| Route | LLM calls | Tokens | Time |
|---|---|---|---|
| sql | 3 (once 4: a retry) | ~450-850 | 2.5-5 s |
| docs | 1 (router only) | ~105 | 0.4 s |
| chitchat | 2 | ~170 | 1.5 s |

- "What is the weather in Paris?" now goes to chitchat: no SQL is written. The router is the "not a DB question" way out that topic 1, part 5 asked for.
- Routing was 12/12, but one SQL answer was wrong: "What did our best customer spend?" summed **all** invoices (2,328.60, should be 49.62). A router only picks the path; it can't fix a mistake inside the path.

### Part 3: router vs everything to SQL

`compare_router.py`: 14 messages (topic 1's 6 DB questions with known answers + part 1's 8 non-DB messages), both versions, one round. Saved to `results/router_compare.md`.

| Version | DB answers right | Non-DB sent to SQL | LLM calls | Tokens | Time |
|---|---|---|---|---|---|
| Router | 6/6 | 0/8 | 2.1 | 284 | 3.4 s |
| All to SQL | 6/6 | 8/8 | 2.1 | 455 | 3.5 s |

- Same DB accuracy. The router adds ~105 tokens to each DB question but saves more on the rest (fixed docs reply, short chat), so ~40% fewer tokens overall.
- Without a router, science claims got answers made of SQL text literals (`SELECT '...'`): "Yes, smoking is strongly linked to lung cancer" and "Aspirin prevents heart attacks in healthy adults", an unchecked claim stated as fact. One answer was just "answer".
- The drummer joke crashed the first run: the model put the joke in a SQL string with an unescaped `'`, sqlglot raised `TokenError`, and the guard only caught `ParseError`. Fixed in p10's `sql_guard.py` (p05's copy has the same gap).

### Part 4: pros and cons

| | Router in front | Everything to one pipeline |
|---|---|---|
| Wrong-path answers | ✅ 0/8 non-DB messages reach SQL | ❌ 8/8; health claims answered as fact |
| Cost | ✅ ~40% fewer tokens on mixed traffic; cheap routes stay cheap | ❌ every message pays for the full pipeline |
| Cost per DB question | ❌ +1 call, +~105 tokens | ✅ no extra step |
| Accuracy inside a path | 🟡 unchanged: a router can't fix wrong SQL | 🟡 same |
| New failure point | ❌ a wrong route sends a message down the wrong path | ✅ none |
| Adding a new path | ✅ one `Literal` value + one `case` | ❌ the one pipeline has to handle everything |
| Testing | ✅ the router is one function with a labelled set and a confusion table | 🟡 only end to end |

**When to use a router**

- Traffic of clearly different kinds (data questions, document questions, small talk), especially when some kinds are much cheaper to serve.
- When one pipeline would be forced to answer things it shouldn't (topic 1's "not a DB question").
- Skip it when nearly all traffic goes to one path: it only adds a call. Check the labelled set again whenever routes or the prompt change.

## Run

```bash
uv run --package p10-agent-design-patterns python projects/p10-agent-design-patterns/<script>.py
```

Tests (no Ollama or DB needed):

```bash
uv run pytest projects/p10-agent-design-patterns -q
```

Needs Postgres with Chinook (`docker compose up -d postgres`; load it once with p05's `load_chinook.py`) and Ollama (`qwen3:8b`).

## Results

| Metric | LLM-orchestrated | App-orchestrated |
|---|---|---|
| Right answers (6 × 3) | 18/18 | 18/18 |
| LLM calls per question | 3.2 (3-4) | 2 |
| Tokens per question | 1,407 | 377 |
| Time per question | 5.0 s | 2.9 s |

| Router (topic 3) | Router | All to SQL |
|---|---|---|
| Routing (12 labelled) | 12/12 | — |
| DB answers right | 6/6 | 6/6 |
| Non-DB sent to SQL | 0/8 | 8/8 |
| Tokens per message | 284 | 455 |
