# Project 3: MCP, exposing the RAG as a standard tool

**Goal:** Expose the Project 2 retriever as an MCP tool usable from Claude Desktop and from LangGraph.

**Builds on:** p02

**Done when:** the same tool works in Claude Desktop and in your agent without code changes.

## TL;DR

**The same `search_papers` tool works in Claude Desktop, Claude Code and our LangGraph agent, with no code changes.** Through MCP, retrieval matches p02 exactly (300 SciFact claims, nDCG@10 0.725 on both), and the protocol adds no measurable latency (~1.3 s per call either way, dominated by the reranker). The parity check also caught a silent bug: an empty Chroma store had turned hybrid + rerank into BM25 + rerank (recall@10 0.856 → 0.817). The agent's verdicts are worse than p02's fixed pipeline (0.42 vs 0.58), and the cause is the agent's prompt and the 3B model, not MCP: llama3.2 almost never answers NOT_ENOUGH_INFO (1 of 20).

## Summary

p03 wraps p02's best retriever (hybrid + rerank over SciFact) in an **MCP server** with one tool, `search_papers`. Three different clients use it without any change to the server: Claude Desktop, Claude Code, and our own LangGraph agent (`rag_agent_v3.py`), which no longer contains a retriever at all.

| Question | Answer |
|---|---|
| What is MCP? | A JSON-RPC protocol between a client (an app with a model) and a server (tools, resources, prompts). The client discovers tools with `tools/list` and calls them with `tools/call`. |
| What does the model see? | Only the tool's name, description and input schema. Docstrings, `Field(description=...)` and limits are the tool's prompt. |
| Does it work in Claude Desktop? | Yes. Claude called `search_papers` 3 times with its own reworded queries and cited the returned `doc_id`s. |
| Does it work in our agent? | Yes. `rag_agent_v3.py` starts the server over stdio and turns its tools into LangChain tools (`mcp_tools.py`). |
| Did MCP change retrieval? | No. Same retriever, same numbers: recall@5 0.775, recall@10 0.856, MRR 0.691, nDCG@10 0.725, identical to p02. Latency per call ~1.3 s both ways. |

Key lessons:

- **Over stdio, stdout belongs to the protocol.** Any `print()` in the server breaks JSON-RPC. The retriever's setup prints are redirected to stderr, which clients keep as the server log.
- **Load once, in the lifespan.** The retriever (BM25, Chroma, reranker) loads when the server starts; every call reuses it. Clients keep one connection open for the whole session.
- **Tool descriptions matter most for small models.** llama3.2 read "~5k abstracts" in the description and sent `max_results: "5000"`. Rewording the description on the server fixed it for every client at once.
- **Validate in the schema.** `Field(ge=1, le=10)` makes the server reject bad arguments before our code runs, and the error goes back to the model so it can retry.
- **Structured output for code, text for models.** A pydantic return type gives the tool an output schema: the eval reads `doc_id`s from `structuredContent` with no parsing.
- **A parity check is cheap insurance.** Wrapping code shouldn't change results, so any difference is a bug. Here it found an empty vector store that nothing had reported.
- **mcp 2.x renamed things.** `FastMCP` is `MCPServer` (`mcp.server.mcpserver`), and Python fields are snake_case (`input_schema`) while the wire format stays camelCase (`inputSchema`). `langchain-mcp-adapters` 0.3.2 still requires `mcp<2`, so p03 has its own ~30-line adapter.

Files:

| File | What it does |
|---|---|
| `mcp_server.py` | The MCP server: `search_papers` tool, lifespan that loads the retriever, stdio transport. |
| `try_server.py` | In-process client: lists the tools, calls one, shows a rejected argument. |
| `mcp_tools.py` | MCP tool → LangChain `StructuredTool` adapter. |
| `rag_agent_v3.py` | The LangGraph agent, with its tools coming from the MCP server (SciFact claims). |
| `eval_mcp.py` | Retrieval parity and agent eval, both over the real stdio transport. |
| `metrics.py` | recall@k, MRR, nDCG, shared by `eval_retrieval.py` and `eval_mcp.py`. |
| `eval_retrieval.py`, `citation.py`, `load_scifact.py` | From p02, unchanged except imports (the retriever is no longer loaded just by importing `citation.py`). |

The Aetheris PDF agent and its `eval.py` stay in p02. The server exposes only SciFact, so p03 is measured on SciFact.

## Start

Copy the previous project's code in, copy its `dependencies` into this project's `pyproject.toml`, and change only what this project teaches:

```bash
cp projects/p02-rag-hybrid/*.py projects/p03-mcp-server/
```

SciFact data lives in `data/local/` (git-ignored). In a git worktree, link it to the main checkout's copy instead of downloading it again:

```bash
ln -s /path/to/main/checkout/data/local data/local
```

## Run

```bash
uv run --package p03-mcp-server python projects/p03-mcp-server/try_server.py     # see what a client sees
uv run --package p03-mcp-server python projects/p03-mcp-server/rag_agent_v3.py   # the agent, tools over MCP
```

### Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`, then quit (⌘Q) and reopen Claude Desktop. Use the full path to `uv`: apps don't get your shell's PATH. Ollama must be running (dense embeddings).

```json
{
  "mcpServers": {
    "course-rag": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--directory", "/path/to/ai-engineer-roadmap",
               "--package", "p03-mcp-server", "python", "projects/p03-mcp-server/mcp_server.py"]
    }
  }
}
```

Server log (its stderr): `~/Library/Logs/Claude/mcp-server-course-rag.log`.

## Results

```bash
uv run --package p03-mcp-server python projects/p03-mcp-server/eval_mcp.py   # retrieval + agent, ~15 min
```

Outputs in `results/`: `mcp_retrieval*.json` and `mcp_agent*.json` (summary + one row per claim).

### Retrieval parity (300 claims, `search_papers` over stdio)

| Metric | p02 direct call | p03 via MCP |
|---|---|---|
| recall@5 | 0.775 | 0.775 |
| recall@10 | 0.856 | 0.856 |
| MRR@10 | 0.691 | 0.691 |
| nDCG@10 | 0.725 | 0.725 |
| ms / query (p50) | 1,321 | 1,283 |
| ms / query (p95) | 1,346 | 1,327 |

Identical, as it should be: the server runs the same function. JSON-RPC over a local pipe costs nothing next to the reranker (the small speed-up is run-to-run noise).

**Bug found by this check.** The first run gave recall@10 0.817. p03's `chroma_db/` held an empty `scifact` collection: Chroma creates one silently when the store is missing, so dense search returned nothing and the server ran BM25 + rerank without any error. Fixed by copying p02's store (or running `load_scifact.py`), and `eval_retrieval.py` now raises if the collection is empty. The earlier Claude Desktop test ran on that degraded retriever.

### Agent via MCP (50 claims, same sample as p02's `citation.py`)

`rag_agent_v3.py` (llama3.2, temperature 0) decides itself what to search. It must answer `VERDICT:` / `EXPLANATION:` with a `[doc:ID]` after each sentence. Citations are checked against every `doc_id` that `search_papers` returned in that run.

| Metric | p02 fixed pipeline | p03 agent via MCP |
|---|---|---|
| Verdict accuracy | 0.58 | **0.42** |
| — SUPPORT (21) | 0.67 | 0.81 |
| — CONTRADICT (9) | 0.44 | 0.33 |
| — NOT_ENOUGH_INFO (20) | 0.55 | **0.05** |
| Replies with ≥1 citation | 0.94 | 0.94 |
| Fabricated citation rate | 0.00 | 0.00 |
| Citation precision | 0.29 | **0.54** |
| Citation recall | 0.78 | 0.68 |
| Searches per claim | 1 (fixed) | 1.0 |
| s / claim (p50) | 7.9 (1.4 retrieval + 6.5 LLM) | 8.4 |

What the numbers say:

- **MCP is not the cause of any difference.** Retrieval is identical; what changed is who drives it. p02 always showed the top 5 abstracts with a prompt built for the verdict. Here the model writes its own query, gets JSON back, and answers under a general agent prompt.
- **The agent almost never says NOT_ENOUGH_INFO** (1 of 20): related abstracts come back, and the 3B model treats "related" as SUPPORT (10) or CONTRADICT (9). This costs the whole accuracy gap.
- **It never searched twice**, although the prompt allows it. llama3.2 takes the first results.
- **Citations: more precise, fewer.** ~1.8 citations per reply instead of 3–5, so precision almost doubles (0.29 → 0.54) and recall drops (0.78 → 0.68). Still 0% fabricated.
- 50 claims: one claim is 2 points of accuracy.

Ideas not tried: give the agent p02's verdict prompt (tests whether the gap is the prompt), a larger model (qwen3:8b) for the agent, and a server-side `instructions` hint about NOT_ENOUGH_INFO, which would reach every client.
