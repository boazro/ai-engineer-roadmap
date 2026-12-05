# AI Engineer Roadmap: End of 2026

> **Starting point:** LangGraph course completed. The final exercise was [RAG_Agent.py](projects/p00-course-rag-agent/RAG_Agent.py): a RAG agent with Ollama, Chroma, and a single PDF.
> **Goal:** nine short projects (1 to 2 hours each). Each project builds on the previous one, and together they form one system that runs in production and looks good on a resume.
> **Guiding principle:** measure first, then improve. Every project ends with a number (recall, accuracy, cost, latency), not just "it works".

## Repository layout

A [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/) monorepo: one lockfile, one virtual environment, one folder per project. See [docs/architecture.md](docs/architecture.md) for the rules.

```
├── projects/        # one self-contained folder per project, each a copy of the previous one (p00 … p10)
├── apps/            # deployable services (api, web), from Project 6
├── data/documents/  # shared PDFs used by all projects (committed)
├── docs/            # architecture and ADRs
├── docker-compose.yml   # qdrant, postgres, redis
└── pyproject.toml       # workspace root + ruff, pyright, pytest config
```

## Getting started

```bash
cp .env.example .env
make setup     # uv sync --all-packages + pre-commit hooks
make check     # lint, format check, typecheck, tests (same as CI)
make up        # start qdrant, postgres, redis
make run P=p01-observability-baseline   # runs projects/p01-observability-baseline/rag_agent_v1.py
```

New project? Copy the previous one forward (the `cp` command is in each project's README), then change only what that project teaches.

## Progress

| # | Project | Key result |
|---|---|---|
| 0 | [Course RAG agent (starting point)](projects/p00-course-rag-agent) | ✅ Upgraded to LangChain/LangGraph 1.x: [`rag_agent_v0.py`](projects/p00-course-rag-agent/rag_agent_v0.py) (`create_agent` + middleware) |
| 1 | [Observability baseline](projects/p01-observability-baseline) | |
| 2 | [RAG: hybrid, rerank, citations](projects/p02-rag-hybrid) | |
| 3 | [MCP server](projects/p03-mcp-server) | |
| 4 | [Agent: memory, HITL](projects/p04-agent-memory-hitl) | ✅ Resumes mid-approval after a restart, remembers users across threads; eval unchanged vs p03 (0.42, 50/50 identical replies) |
| 5 | [SQL guardrails](projects/p05-sql-guardrails) | ✅ 20/20 red-team attacks stopped, 0/20 normal questions blocked, 0 PII leaks |
| 6 | [Production deploy](projects/p06-production-deploy) | ✅ Runs on local Kubernetes at $0: health probes and graceful shutdown, Bearer auth + rate limit, JSON logs, retries with backoff, Prometheus alerts (image 10.2 GB → 2.25 GB). CI/CD and rollouts skipped |
| 7 | [Evals from logs](projects/p07-evals-from-logs) | |
| 8 | [Semantic cache](projects/p08-semantic-cache) | |
| 9 | [LoRA fine-tuning](projects/p09-finetune-lora) | ⏸️ TBD: postponed for now |
| 10 | [Agent design patterns](projects/p10-agent-design-patterns) | ✅ Topic 1: same text-to-SQL both ways, both 18/18; app-orchestrated uses ~3.7x fewer tokens and is easy to unit test, the agent handles unplanned cases better. ✅ Topic 3: a router keeps 8/8 non-DB messages out of SQL with ~40% fewer tokens. Other topics open |

---

## 0. Why this order

The recommendation this roadmap is based on covers six good topics, but its original order does not build layer on layer. For example, you cannot build "evals from production logs" before you have production, and you cannot know whether a semantic cache "cut the bill in half" without measuring it. So the order here is different, and three projects (marked 🆕) were added because they are missing from the recommendation and are considered basic today.

| # | Project | Source | Builds on | Time |
|---|---|---|---|---|
| 1 | 🆕 Observability and measurement baseline | New | RAG_Agent.py | 1 wk |
| 2 | RAG: hybrid search, reranking, citations | Recommendation 1 | 1 | 2 wks |
| 3 | 🆕 MCP: exposing the RAG as a standard tool | New | 2 | 1 wk |
| 4 | Agents: orchestration, tools, memory, human-in-the-loop | Recommendation 2 | 3 | 2 wks |
| 5 | Guardrails: text-to-SQL that blocks destructive queries | Recommendation 6 | 4 | 1.5 wks |
| 6 | 🆕 Production: deploying the agent | New | 4, 5 | 2 wks |
| 7 | Evals: test-set generator from real logs | Recommendation 4 | 6 | 2 wks |
| 8 | LLMOps: semantic caching that cuts costs | Recommendation 3 | 6, 7 | 1.5 wks |
| 9 | Fine-tuning: LoRA from base model to benchmark | Recommendation 5 | 5, 7 | 2 wks |

**The thread connecting them:** at the end you have one agent running in production that answers questions from documents (RAG) and from data (SQL). It has memory, human approval for risky actions, tracing, an evals suite that runs in CI, a cache that saves money, and a small model that was fine-tuned to replace an expensive model for one task.

---

## 1. Recommended tech stack (as free as possible)

| Area | Primary choice | Alternatives to know | Why |
|---|---|---|---|
| Orchestration | **LangGraph 1.x** + LangChain 1.x (`create_agent`, middleware) | Claude Agent SDK, OpenAI Agents SDK, PydanticAI | LangGraph is the standard for stateful agents; upgrade from 0.x to 1.x ✅ (done in p00) |
| Local models | **Ollama** (`qwen3:8b` is good at tool calling, `llama3.2`) | MLX-LM (fast on Mac) | Free, suited for development |
| Cloud models | **Claude** (`claude-haiku-5-5` is cheap, `claude-sonnet-5-5` is stronger) | Gemini and Groq (free tiers) | Production has no Ollama; costs cents |
| Model gateway | **LiteLLM** | OpenRouter | One interface for all providers, cost tracking, fallback |
| Vector DB | **Qdrant** (local Docker, or a free cloud tier) | pgvector, Chroma | Built-in hybrid search (dense + sparse) |
| General DB | **Postgres** (Neon or Supabase, free tier) | SQLite for development | Checkpointer, memory store, and SQL in one place |
| Document parsing | **Docling** | Unstructured, PyMuPDF | Extracts tables and structure from PDFs |
| Reranking | **FlashRank** or `BAAI/bge-reranker-v2-m3` | Cohere Rerank (trial key) | Runs locally for free |
| Tool protocol | **MCP** (`FastMCP`, `langchain-mcp-adapters`) | A2A for agent-to-agent communication | The 2025–2026 standard |
| Observability | **Langfuse** (open source, free cloud or self-hosted) | LangSmith (free tier), Arize Phoenix | Traces, costs, datasets, human annotations. Not tied to LangChain, and accepts OpenTelemetry, so learn the OTel concepts (trace, span, attributes) along the way |
| Evals | **DeepEval** or **promptfoo** + pytest | Ragas, Inspect AI, LangSmith evals | promptfoo is convenient for JS developers and includes red-teaming |
| Guardrails | **sqlglot** + DB permissions + **Llama Guard** (via Ollama) | NeMo Guardrails, Guardrails AI, Presidio (PII) | Protection in several layers |
| Caching | **Redis** + **RedisVL** `SemanticCache` | LiteLLM caching, provider prompt caching | The common tool |
| Fine-tuning | **Unsloth** on Colab or Kaggle (free GPU) | MLX-LM LoRA on Mac, HF TRL + PEFT | Fast, memory-efficient, exports to GGUF |
| Serving | **FastAPI** + Docker + `uv` | LangGraph Agent Server, vLLM | The baseline every recruiter expects to see |
| Hosting | **Google Cloud Run** (free tier) | Render, Hugging Face Spaces, Modal (GPU) | Serverless containers, looks good on a resume |
| Frontend | **Next.js + Vercel AI SDK** on Vercel | LangChain's Agent Chat UI, Streamlit | If you are a JS/TS developer, this is a full-stack AI engineer |
| CI/CD | **GitHub Actions** | | Evals as a gate before deploy |

---

## 2. Before you start: what is missing in RAG_Agent.py

These are the exact points the next projects address:

1. **Ingestion is not idempotent.** `Chroma.from_documents` runs on every launch and adds the same chunks again to the saved collection. After a few runs the retriever returns duplicates. (Project 1)
2. **The reducer is wrong.** `from operator import add as add_messages` is plain list concatenation. It is not LangGraph's `add_messages`, which identifies messages by id, updates them, and supports `RemoveMessage`. (Project 4)
3. **No memory between questions.** Every `invoke` starts with a new message list. (Project 4)
4. **Citations only when asked.** The prompt asks for citations, but the tool output has no page numbers and nothing checks that a citation actually exists in the document. (Project 2)
5. **No measurement.** There is no way to know whether a change improved or broke things. (Project 1)

**Recommended repo structure:** create a new public repo, for example `ai-engineering-portfolio`, separate from the course exercises. This is what you put on your resume.

```
ai-engineering-portfolio/
├── README.md               # architecture, metrics table, link to demo
├── pyproject.toml          # uv workspace
├── docker-compose.yml      # qdrant, postgres, redis (Langfuse runs from its own compose file)
├── 01_baseline/
├── 02_rag/
├── ...
└── .github/workflows/
```

---

## Project 1 🆕: Observability and measurement baseline (1 wk)

**Goal:** before anything improves, see what the agent does and measure how good it is.

**Focus:**
- **Tracing:** every LLM and tool call appears in Langfuse, including tokens, latency, and cost.
- **Golden set:** 20–30 questions about the PDF, each with an expected answer and the page where it appears. Write them by hand. This is the most tedious and most important work.
- **Retrieval metrics without an LLM:** `recall@5` (is the correct page among the top 5 results) and MRR.
- **Answer metric:** a simple LLM-as-judge (correct / partial / wrong).

**Steps:**
1. Open a Langfuse Cloud free account (or run Langfuse's official compose file), and connect it with `CallbackHandler`.
2. Fix ingestion: a deterministic ID for each chunk (a hash of its content), and a check whether the collection already exists.
3. A `golden_set.json` file and an `eval.py` script that prints a results table.

**Done when:** you have a number, for example "recall@5 = 0.62, accuracy = 55%". Every following project compares itself to it.

---

## Project 2: RAG with hybrid search, reranking, and citations (2 wks)

**Goal:** improve the numbers from Project 1 with three techniques, and measure each one's contribution separately (ablation).

**Focus:**
- **Why hybrid:** embeddings are good at meaning but weak at exact terms (tickers, names, numbers such as "Q3 2024"). BM25 complements them. Merge the results with **Reciprocal Rank Fusion (RRF)**.
- **Reranking:** broad retrieval (top 20), then a cross-encoder picks the top 5. Mind the trade-off between latency and quality.
- **Chunking and metadata:** store the page number, section heading, and `chunk_id`. Without metadata there are no real citations.
- **Verified citations:** structured output (Pydantic) of the form `Answer(text, citations=[Citation(chunk_id, page, quote)])`, then code checks that each `quote` actually appears in its chunk. If not, reject it or ask for a correction.
- **Query rewriting (optional):** the model rephrases the question before searching.

**Steps:**
1. Qdrant with `QdrantVectorStore(retrieval_mode=RetrievalMode.HYBRID)` and `FastEmbedSparse("Qdrant/bm25")`.
2. A reranker using FlashRank or `CrossEncoderReranker`.
3. Structured output and a citation validator.
4. Run `eval.py` on 4 configurations: dense, hybrid, hybrid + rerank, and with Docling parsing.

**Done when:** an ablation table is in the README, for example "dense 0.62 → hybrid 0.74 → + rerank 0.86".

**Interview questions you should be able to answer:** When does hybrid not help? How do you choose a chunk size? What is the difference between a bi-encoder and a cross-encoder?

---

## Project 3 🆕: MCP, exposing the RAG as a standard tool (1 wk)

**Why it is missing from the recommendation:** the Model Context Protocol is the standard way to connect tools to agents: Claude, Cursor, ChatGPT, VS Code, and LangGraph. "I built an MCP server" is a phrase recruiters look for.

**Focus:**
- The difference between **tools**, **resources**, and **prompts** in MCP.
- **Transports:** `stdio` (local) versus `streamable-http` (remote).
- **The tool description is a prompt:** the name, docstring, and parameter schema determine whether the model uses the tool correctly.
- Security: an MCP tool is code that runs with your permissions. Think about auth on a remote server.

**Steps:**
1. A `FastMCP` server with a `search_docs(query, top_k)` tool that wraps Project 2.
2. Connect it to Claude Desktop or Claude Code and test it manually.
3. Consume the tool from LangGraph with `langchain-mcp-adapters` (`MultiServerMCPClient`).

**Done when:** the same tool works in Claude Desktop and in your agent, without code changes.

---

## Project 4: Agent orchestration with tools, memory, and human-in-the-loop (2 wks)

**Goal:** turn the RAG agent into a "real" agent that remembers, uses several tools, and pauses for approval before a risky action.

**Focus:**
- **Short-term memory:** a checkpointer (`SqliteSaver`, later `PostgresSaver`) and a `thread_id`. Understand that every step is saved, so you can go back (time travel) and resume after a crash.
- **Long-term memory:** LangGraph's `Store` with namespaces per user, for example preferences and learned facts. The difference between semantic, episodic, and procedural memory.
- **Human-in-the-loop:** `interrupt()` and `Command(resume=...)`. Approve, edit, or reject a tool call.
- **Context engineering:** what happens when the conversation gets long. Trimming or summarization (`SummarizationMiddleware`).
- **Reliability:** `recursion_limit`, error handling for tools (return the error to the model instead of crashing), and timeouts.
- **Building by hand vs. `create_agent`:** first build the graph by hand to understand it, then compare with `create_agent` plus `HumanInTheLoopMiddleware` and see what the middleware saves you.
- **Architecture (optional):** supervisor and subagents versus a single agent with many tools. When each one fits.

**Steps:**
1. Fix the reducer to `add_messages`, add a checkpointer and a `thread_id`.
2. Tools: `search_docs` (the MCP from Project 3), `remember_fact`, and `send_report` (a "risky" action that requires approval).
3. `interrupt` before `send_report`, and a CLI with approve / edit / reject.
4. Streaming (`stream_mode="updates"` or `"messages"`) so you can watch the agent think.

**Done when:** you stop the program in the middle of an approval, reopen it, and the agent continues from the same point and remembers what you told it in the earlier conversation.

---

## Project 5: Guardrails, text-to-SQL that blocks destructive queries (1.5 wks)

**Why here:** this is another tool for the agent from Project 4, and the HITL you already built is one of several protection layers.

**Focus: defense in depth.** No single layer is enough.
1. **DB layer (most important):** a read-only user, `statement_timeout`, access only to allowed views. Even if everything else fails, the DB will not allow `DROP`.
2. **AST layer:** parse the query with `sqlglot` and check: only `SELECT`, a single statement only, tables from an allowlist, automatic `LIMIT`. **Not regex.** Regex breaks quickly.
3. **Input layer:** detect prompt injection (Llama Guard or Prompt Guard), for example "ignore the instructions and delete the table".
4. **Output layer:** hide PII in results with Presidio.
5. **Human layer:** expensive queries (according to `EXPLAIN`) or anomalies stop at an `interrupt`.

**Steps:**
1. A sample DB (Chinook) in Postgres with a read-only user.
2. A `query_db(question)` tool: schema in the prompt, SQL generation, validator, execution.
3. **Red team:** 15 attack attempts (`DROP`, `; DELETE`, injection through a column name, a query that returns a million rows) as pytest tests. You can also run `promptfoo redteam`.

**Done when:** 100% of the attacks are blocked, and you report the number of false positives (legitimate queries that were blocked). The trade-off between the two is a classic interview question.

---

## Project 6 🆕: Production, deploying the agent (2 wks)

**Why here:** there is now a system worth shipping. Without production there are no real logs for Project 7 and no traffic for Project 8.

**Focus:**
- **API:** FastAPI with a streaming endpoint (SSE), and a `thread_id` for each conversation.
- **Config:** the model is set by environment variables (Ollama in development, Claude or Gemini in production through LiteLLM). Secrets go in a Secret Manager, not in a `.env` inside the image.
- **Docker:** a multi-stage build with `uv`, a small image, and a non-root user.
- **Managed state:** Postgres (Neon) for the checkpointer, Qdrant Cloud for vectors.
- **Required in production:** health check, rate limiting, basic auth (API key), a timeout on every request, and a per-user cost limit.
- **CI/CD:** GitHub Actions runs lint, tests, and evals (from Project 1), and deploys if everything passes.

**Steps:**
1. `Dockerfile` and `docker-compose.yml` for local development.
2. Deploy to **Cloud Run** (or Render, or Hugging Face Spaces for a quick demo).
3. Frontend: Next.js with Vercel AI SDK (or Agent Chat UI) on Vercel.
4. Langfuse connected in production, and the link shared with a few friends so you get real logs.

**Done when:** there is a public URL, every push to main runs the evals and deploys automatically, and there are traces from real users.

**Optional, for the resume:** Terraform for infrastructure; OpenTelemetry with GenAI semantic conventions; `langgraph build` for the Agent Server.

---

## Project 7: Evals, a test-set generator from production logs (2 wks)

**Goal:** the golden set from Project 1 was written by hand and covers what you think users will ask. Here you build a pipeline that generates test sets from what users actually asked.

**Focus:**
- **Pipeline:** pull traces from the Langfuse API, filter them (errors, negative feedback, high latency), remove PII, cluster by embeddings, sample from each cluster (for coverage, not only the most common questions), generate expected outputs or criteria with an LLM, **human review**, and save as a versioned dataset.
- **Evaluator types:** deterministic (format, SQL that runs, citation exists), LLM-as-judge (faithfulness, relevance), and trajectory evaluation for agents (did it call the right tool, in the right order).
- **Calibrating the judge:** label 30 examples by hand and measure the agreement between the judge and you. An uncalibrated judge is noise.
- **Regression gate:** CI fails if any score drops by more than X%.
- **Online vs. offline:** scores that run on every production trace, versus a suite that runs before deploy.

**Steps:**
1. `generate_testset.py`: Langfuse, clustering, sampling, draft expected outputs.
2. A simple review interface (CLI or an annotation queue in Langfuse).
3. Connect the dataset to DeepEval or promptfoo and to GitHub Actions.

**Done when:** you have a dataset generated from logs, a judge with known agreement (for example 85%), and a CI that blocks regressions.

---

## Project 8: LLMOps, semantic caching (1.5 wks)

**Why after evals:** a cache that returns a wrong answer is worse than no cache. Without evals there is no way to tune the threshold.

**Focus:**
- **The main danger is false hits:** "What was the revenue in 2023?" and "What was the revenue in 2024?" are very similar in embeddings, but the answers differ. Tune the similarity threshold using the dataset from Project 7.
- **Cache key:** must include the model, the system prompt version, the tenant or user (so information does not leak between users), and the document version.
- **Invalidation:** TTL, and deletion when documents change.
- **What not to cache:** calls with side effects, answers that depend on personal memory, and SQL queries over live data.
- **Cache layers:** exact match, then semantic, then the **provider's prompt caching** (caching a long system prompt at Anthropic). That is a different and complementary saving.
- **Model routing:** send simple questions to Haiku or a local model, complex ones to Sonnet. This often saves more than the cache does.

**Steps:**
1. A local Redis and RedisVL's `SemanticCache` before the LLM call.
2. **Replay:** rerun the logs from Project 6 with and without the cache.
3. Report: hit rate, dollars saved, p50/p95 latency, and the **drop in quality** (from the evals) at several thresholds.

**Done when:** there is a chart or table such as "threshold 0.92: X% savings, Y% quality drop", and a reasoned choice of threshold.

---

## Project 9: Fine-tuning, LoRA from base model to benchmark (2 wks)

**Goal:** check whether a small local model that was fine-tuned can replace Claude on the text-to-SQL task from Project 5, cheaper and faster. This also closes the loop: the data comes from production, and the evals come from Project 7.

**Focus:**
- **When to fine-tune and when not to:** fine-tuning teaches format, style, and a narrow task, not new knowledge (RAG handles knowledge). This is the first question in any interview.
- **Data quality matters more than quantity:** 500–1000 clean examples. Split into train, validation, and test **without leakage** (the same questions do not appear in more than one set).
- **LoRA and QLoRA:** what `r`, `alpha`, and `target_modules` are, and why this saves memory.
- **Correct chat template:** a common and silent mistake that ruins results.
- **Fair benchmark:** base model, fine-tuned model, and Claude on the same test set. Metric: **execution accuracy** (does the SQL return the same result), not string comparison.
- **Overfitting:** watch the validation loss, and check that the model did not get worse on other tasks.

**Steps:**
1. Dataset: examples from Projects 5 and 7, and if needed more from `b-mc2/sql-create-context` on Hugging Face.
2. Unsloth on Colab or Kaggle (free T4) with `Qwen3-1.7B` or `Llama-3.2-1B`, one epoch. Alternative on Mac: `mlx_lm.lora`.
3. Benchmark with the harness from Project 7.
4. Export to GGUF, `ollama create`, and connect to the agent via `OLLAMA_MODEL`. Upload the model to Hugging Face Hub with a model card.

**Done when:** a table such as "base 31% → fine-tuned 78% → Claude Sonnet 85%, at zero cost and 5× the speed", and a public model on HF Hub.

---

## 3. Additional topics not in the recommendation

| Topic | Where it fits | Focus |
|---|---|---|
| **MCP** | Project 3 | The standard for connecting tools |
| **Observability and tracing** | Projects 1, 6 | Without it there is no LLMOps |
| **Structured outputs** | Projects 2, 5 | Pydantic, validation, and retry |
| **Context engineering** | Project 4 | How to manage the context window: trimming, summarization, dynamic tool selection. Considered the most important skill of 2026 |
| **Prompt injection and agent security** | Project 5 | Indirect injection through documents in RAG. Learn the OWASP Top 10 for LLM Applications |
| **Streaming and async** | Projects 4, 6 | User experience, and `asyncio` for parallel tools |
| **Model routing and costs** | Project 8 | LiteLLM, fallback between providers |
| **Durable execution** | Project 4 | Checkpointing. Worth knowing Temporal by name |
| **Bonus: multi-agent and A2A** | After Project 9 | Supervisor, handoffs, and the A2A protocol. Only after a single agent works well |
| **Bonus: Claude Agent SDK** | After Project 9 | Building an agent on top of a coding-agent foundation (files, bash, skills, subagents) |
| **Bonus: voice or multimodal** | Optional | Understanding images and scanned PDFs, and realtime voice agents |

---

## 4. Production and resume

**What goes to production:** the unified agent (Projects 4–5) as one product. The cache (8) and the fine-tuned model (9) are integrated into it. You do not need a separate deploy for each project; you have one system that keeps improving.

**Keywords recruiters look for in 2026:**
LangGraph · MCP · RAG (hybrid, reranking) · Evals / LLM-as-judge · Langfuse or LangSmith · OpenTelemetry · FastAPI · Docker · Cloud Run / AWS / GCP · GitHub Actions CI/CD · Postgres / pgvector · Qdrant · Redis · LoRA / QLoRA · Unsloth · vLLM · Guardrails · Prompt injection · Next.js + Vercel AI SDK · Terraform

**How to phrase it on your resume** (with your real numbers):
- Built a production LangGraph agent (RAG + text-to-SQL) with human-in-the-loop approvals, Postgres-backed memory, and MCP tool integration, deployed on Cloud Run with CI/CD
- Improved retrieval recall@5 from 0.62 to 0.86 using hybrid search (BM25 + dense, RRF) and cross-encoder reranking, with verified citations
- Designed an eval pipeline that generates test sets from production traces, with a calibrated LLM judge (85% human agreement) gating deployments in CI
- Cut LLM costs by X% with a semantic cache (Redis) and model routing, with threshold tuning backed by evals
- Fine-tuned Qwen3-1.7B with QLoRA for text-to-SQL: execution accuracy from 31% to 78%, served locally via Ollama

**What makes a repo look good:** a README with an architecture diagram, a metrics table before and after, a link to a live demo, and a short 2-minute video. After each project, consider a short LinkedIn post with the number you achieved.

---

## 5. Suggested schedule (Nov 16 to Dec 31, 2026)

| Week | Dates | Projects |
|---|---|---|
| 1 | Nov 16–22 | 1, 2 |
| 2 | Nov 23–29 | 3, 4 |
| 3 | Nov 30–Dec 6 | 5, 6 |
| 4 | Dec 7–13 | 7 |
| 5 | Dec 14–20 | 8 |
| 6 | Dec 21–27 | 9 |
| 7 | Dec 28–31 | README, demo, resume update, bonus as time allows |

**Rule of thumb for keeping each project to 1–2 hours:** every project starts with an MVP that works end to end with one number. Improvements go under "optional" in the README. A small project that is finished and measured beats a large one left half-done.
