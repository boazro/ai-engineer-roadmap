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
| 4 ✅ | `Dockerfile` (multi-stage, uv, non-root) + `docker-compose.yml` | "Works on my machine"; running as root |
| 4b ✅ | CPU-only torch on Linux: image 10.2 GB → 2.25 GB | Slow uploads and slow cold starts from 4 GB of unused GPU code |
| 5 ↩️ | p05's guarded `query_db` + injection check: added, then **reverted** | A 3.37 GB image for a demo; see "Part 5 (reverted)" |
| 6 ✅ | Config and secrets: `config.py` (env variables, checked at startup), `.env.example` | One image per environment; secrets in the image or git; late failures from a bad setting |
| 7 ✅ | Health checks (`/health`, `/ready`, Docker `HEALTHCHECK`) and graceful shutdown | Traffic sent to a server that isn't ready; requests dropped during a deploy |
| 8 ✅ | Logs: one JSON line per request to stdout (structlog, `json_logs.py`), with a request ID | Logs you can't search, or log files lost with the container |
| 9 ✅ | Protecting the endpoint: Bearer API key, rate limit (slowapi), timeout, question length (`security.py`) | Strangers running up the bill or blocking the server |
| 10 ✅ | First deploy to Kubernetes (local, OrbStack, $0): Deployment with probes, Service, Secret, disk (`k8s/`) | A crashed app staying down; lost conversations on restart; deploying by hand |
| 10b ✅ | Calling a remote model safely: retry with exponential backoff + jitter (`resilience.py`); idempotency (`Idempotency-Key`, `idempotency.py`) | One network blip failing a user's question; all copies retrying at once ("thundering herd"); a client's retry answering, and saving to the thread, twice |
| 11 ⏭️ | CI/CD: GitHub Actions, evals as the gate (skipped for now) | Manual deploys; a worse version reaching users |
| 12 ⏭️ | Rollouts and rollback (staging, traffic split) (skipped for now) | A bad deploy that's hard to undo |
| 13 ✅ | Monitoring: `/metrics` + Prometheus alert rules in Kubernetes; Langfuse traces linked to thread and request ID | Finding out from users that it's broken |

From part 6 on, p06 teaches deployment only; the agent's logic doesn't change.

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
# your settings: copy the template, then set API_KEY in .env (required, see the comment there)
cp projects/p06-production-deploy/.env.example projects/p06-production-deploy/.env
uv run --package p06-production-deploy uvicorn server:app --app-dir projects/p06-production-deploy --reload
curl http://localhost:8000/
curl http://localhost:8000/health   # alive?
curl http://localhost:8000/ready    # can it answer? (503 if Ollama is down)
# /chat needs the key: load it from .env into this shell
export $(grep ^API_KEY= projects/p06-production-deploy/.env)
curl -X POST http://localhost:8000/chat -H 'Content-Type: application/json' -H "Authorization: Bearer $API_KEY" \
     -d '{"question": "Aspirin reduces the risk of colorectal cancer."}'
# continue the same conversation: send back the thread_id from the last answer
curl -X POST http://localhost:8000/chat -H 'Content-Type: application/json' -H "Authorization: Bearer $API_KEY" \
     -d '{"question": "Which claims have I asked about?", "thread_id": "<thread_id>"}'
# streaming (-N = print each event as it arrives)
curl -N -X POST http://localhost:8000/chat/stream -H 'Content-Type: application/json' -H "Authorization: Bearer $API_KEY" \
     -d '{"question": "Vitamin D prevents fractures."}'
```

Open http://localhost:8000/docs to see and try every endpoint in the browser ("Authorize" button: paste the key).

### In Docker

```bash
# from the repo root; needs chroma_db (load_scifact.py above), Ollama running on the Mac,
# and .env with API_KEY (compose passes it in; without it the container exits at startup)
docker compose -f projects/p06-production-deploy/docker-compose.yml up --build
# port 8000 taken? API_PORT=8010 docker compose ... up --build
docker compose -f projects/p06-production-deploy/docker-compose.yml down
```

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

## Part 4: Docker

- `Dockerfile`, two stages. **Build:** `uv sync --frozen --no-dev` installs exactly `uv.lock` into `.venv`. **Run:** a fresh `python:3.12-slim` with only `.venv` and our `.py` files, running as user `app`, not root.
- `Dockerfile.dockerignore`: an allow-list. Only `pyproject.toml`, `uv.lock` and p06's code go into the build, never `.env`, `.venv` or `chroma_db`.
- `docker-compose.yml`: builds and runs the image with one command. Ollama stays on the Mac (`OLLAMA_HOST=http://host.docker.internal:11434`). `chroma_db` and the corpus are lent from the Mac as volumes; managed storage replaces them later.

Two bugs found only in the container:

| Bug | Why | Fix |
|---|---|---|
| Reranker download: `PermissionError` | Docker created the model-cache volume as root; the app runs as `app` | `mkdir` the folder in the image as `app`, so the volume takes its owner |
| `search_papers`: "Failed to connect to Ollama" | The MCP library starts the server process with only a few safe env variables, so `OLLAMA_HOST` was lost and it looked at `localhost` (the container) | `env=dict(os.environ)` in `MCP_SERVER` |

| Check | Result |
|---|---|
| `whoami` in the container | ✅ `app` |
| `POST /chat` (aspirin claim) | ✅ `VERDICT: SUPPORT` with citations, ~21 s |
| `POST /chat/stream` | ✅ tokens arrive one by one |
| Image size | ❌ **10.2 GB**: `nvidia` 3.3 GB + `triton` 0.9 GB are GPU libraries torch pulls on Linux. There's no GPU in the container, so they're dead weight. Fixed in 4b. |

## Part 4b: a smaller image (CPU-only torch)

`pyproject.toml` tells uv to take `torch` from PyTorch's CPU-only index (`download.pytorch.org/whl/cpu`) on Linux. `explicit = true` means only torch comes from there. `torch` is also listed as a direct dependency, because a source only applies to packages the project lists itself.

The workspace has one `uv.lock`, so the change applies to every project on Linux. That's fine: none of them uses a GPU. On the Mac it's the same torch 2.15.0, and `mps` (Apple GPU) still works.

| | Before | After |
|---|---|---|
| Image | 10.2 GB | **2.25 GB** |
| `.venv` in the image | 6.2 GB | 1.6 GB |
| torch | 2.15.0 + `nvidia-*`, `triton` | 2.15.0+cpu |
| `POST /chat` (aspirin claim) | ✅ SUPPORT, ~21 s | ✅ SUPPORT, ~25 s, 0 errors |

## Part 5 (reverted): p05's guards

Commit `113ef00` added p05's `query_db` tool and the injection check on every question. It worked (2/3 music questions right, injection refused), but the image grew from 2.25 GB to **3.37 GB** (Presidio, the spaCy model, transformers), plus a ~0.7 GB DeBERTa download on first start. That's a lot for a demo, so it was reverted to keep the deployed image light. See the commit for the code and test results.

Trade-off: the public API has **no prompt-injection check** now. A lighter guard (a hosted classifier, or a stronger model) can come back later.

## Part 6: config and secrets

`config.py` holds every setting in one `Settings` class (`pydantic-settings`). Each field comes from the environment variable with the same name. The agent, the retriever and the server read `settings.<name>` instead of calling `os.getenv` in different files.

- **Where a value comes from**, highest wins: a real environment variable → `projects/p06-production-deploy/.env` → the default in `config.py`.
- **`.env`** is git-ignored and never copied into the image. `.env.example` is the committed template. `docker-compose.yml` passes `.env` in at run time (`env_file`, optional). In the cloud, Secret Manager does this (part 10).
- **Checked at startup:** a bad value stops the server before it takes any request.
- **Secrets are `SecretStr`:** the startup log shows the settings, but secrets as `**********`.

| Check | Result |
|---|---|
| `OLLAMA_HOST=localhost-11434` | ✅ won't start: "ollama_host: Input should be a valid URL" |
| `.env` has `OLLAMA_MODEL=from-dotenv` | ✅ `settings.ollama_model == "from-dotenv"` |
| … and `OLLAMA_MODEL=from-env-var` is set too | ✅ the env variable wins |
| Startup log with `LANGFUSE_SECRET_KEY` set | ✅ `'langfuse_secret_key': '**********'`, value found 0 times |
| Docker: `.env` files inside the image | ✅ 0 |
| Docker: secret from `.env` in the running container | ✅ set, and 0 times in the logs |
| Docker: `ollama_host` in the startup log | ✅ `http://host.docker.internal:11434/` (compose's `environment:` wins over `.env`) |
| `POST /chat` (aspirin claim), local and Docker | ✅ `VERDICT: SUPPORT` |

## Part 7: health checks and graceful shutdown

- **`GET /health`** (liveness): always `{"status": "ok"}` if the process answers. If it fails, the platform restarts the container.
- **`GET /ready`** (readiness): also asks Ollama (`/api/tags`, 2 s timeout). Ollama down → 503, and the platform sends traffic to another copy but doesn't restart this one.
- **Docker `HEALTHCHECK`**: calls `/health` every 30 s; `docker ps` shows `(healthy)` or `(unhealthy)`.
- **Graceful shutdown**: on SIGTERM, uvicorn refuses new connections, finishes open requests (up to 50 s), then the lifespan closes MCP and SQLite. Compose waits 60 s before SIGKILL (`stop_grace_period`; Docker's default is 10 s, shorter than one `/chat`). Exec-form `CMD [...]` makes uvicorn PID 1, so it gets the signal.

| Check | Result |
|---|---|
| `/health`, `/ready` | ✅ 200, 200 |
| `OLLAMA_HOST=http://localhost:9` (nothing there) | ✅ `/health` 200, `/ready` 503 `"Ollama: ConnectError"` |
| SIGTERM 3 s into a `/chat` | ✅ the chat finished (200, 15 s), then "Shutdown: open requests finished…" |
| New request 1 s after SIGTERM | ✅ connection refused |
| Docker: `docker ps` | ✅ `Up 25 seconds (healthy)` |
| Docker: `compose stop` during a `/chat` | ✅ chat 200 after 15 s, container exit code 0 |

## Part 8: JSON logs

- **`json_logs.py`** ([structlog](https://www.structlog.org/)): our log lines are JSON objects on stdout: `time`, `severity`, `message`, plus our own fields (`logger.info("request", status=200)`). `severity` and `message` are the names Google Cloud Logging reads (part 10).
- **One line per request** (a middleware in `server.py`): `request_id`, `method`, `path`, `status`, `duration_ms`. The question itself is never logged (it can hold personal data).
- **Request ID**: bound once per request with `bind_contextvars`, so every line logged during that request gets it (e.g. `"chat answered"` with its `thread_id`). Also sent back in the `X-Request-ID` header, and in the body of a 500. If the caller (e.g. a load balancer) sends one, it's kept.
- **A crash** is logged once, with the traceback in an `exception` field; the caller gets only `{"error": "internal error", "request_id": ...}`.
- **Kept minimal:** uvicorn's own lines (startup, and its access line `"POST /chat HTTP/1.1" 200 OK`) stay plain text. Making them JSON too needs a bridge from Python's `logging` to structlog.
- **`LOG_LEVEL`** (new setting, default `INFO`). Health checks are logged at `DEBUG`, so they don't flood the logs.

```bash
# read the logs as a table of requests (needs jq)
docker compose -f projects/p06-production-deploy/docker-compose.yml logs api --no-log-prefix \
  | jq -Rr 'fromjson? | select(.message=="request") | [.request_id, .path, .status, .duration_ms] | @tsv'
```

(`-R` + `fromjson?`: skip the lines that aren't JSON, such as uvicorn's.)

| Check | Result |
|---|---|
| `POST /chat` | ✅ `{"method": "POST", "status": 200, "duration_ms": 7839, "request_id": "a330b9395720", "path": "/chat", ...}` |
| `"chat answered"` line | ✅ has the same `request_id`, without passing it in |
| `X-Request-ID: from-load-balancer-42` sent | ✅ same id in the response header and the log |
| Our `/health` line at `INFO` / at `DEBUG` | ✅ not logged / logged (uvicorn's text access line still shows it) |
| `/chat` with Ollama down | ✅ 500 `{"error": "internal error", "request_id": ...}`; one `ERROR` line with the traceback |
| `LOG_LEVEL=LOUD` | ✅ won't start: "Input should be 'DEBUG', 'INFO', 'WARNING' or 'ERROR'" |

Also plain text: a few startup lines printed by libraries (torch, Hugging Face, Langfuse) and by the MCP server process. They aren't request logs; Cloud Logging still collects them, as unstructured text.

## Part 9: protecting the endpoint

A public URL can be called by anyone, and every question costs model time (or money with a hosted model). `/chat` and `/chat/stream` now check, in this order, before the agent runs:

- **API key** (`security.py`): the standard header `Authorization: Bearer <key>` must hold `API_KEY` (FastAPI's `HTTPBearer`). Wrong, missing, or another scheme (`Basic ...`) → **401** with `WWW-Authenticate: Bearer`. `API_KEY` has no default: the server won't start without one (at least 16 characters), so it can't run open by mistake. Compared with `secrets.compare_digest` (no timing hints).
- **Rate limit** ([slowapi](https://github.com/laurentS/slowapi)): at most `RATE_LIMIT_PER_MINUTE` (10) requests per key in any 60 s (`moving-window`), shared by `/chat` and `/chat/stream` (`shared_limit`, `scope="chat"`). Answers carry `X-RateLimit-Limit/-Remaining/-Reset`; over → **429** with `Retry-After`. Counted per hash of the key, never the key itself. In memory, so each server copy counts on its own; `storage_uri="redis://..."` makes all copies share one counter.
- **Question length**: 1–2000 characters, else **422**.
- **Timeout**: `REQUEST_TIMEOUT_S` (60). `/chat` → **504**; `/chat/stream` already sent 200, so it sends `{"error": "timeout"}` and `[DONE]`.

`/`, `/health` and `/ready` stay open: the platform calls them without a key.

| Check | Result |
|---|---|
| No key / wrong key / `X-API-Key` header / `Basic` scheme | ✅ 401 `missing or wrong API key`, `WWW-Authenticate: Bearer` (also `/chat/stream`) |
| `/health` without a key | ✅ 200 |
| Right key | ✅ `/chat` 200 SUPPORT, `x-ratelimit-remaining: 9`; `/chat/stream` tokens |
| 2001-character question | ✅ 422 `String should have at most 2000 characters` |
| `RATE_LIMIT_PER_MINUTE=3`: `/chat`, `/chat/stream`, `/chat`, then a 4th | ✅ 429 `Rate limit exceeded: 3 per 1 minute`, `retry-after: 57` (on both endpoints); a wrong key still gets 401 |
| `REQUEST_TIMEOUT_S=1` | ✅ `/chat` 504 `no answer within 1 s`; stream: `{"error": "timeout"}`, `[DONE]` |
| `API_KEY` unset / empty / `short` | ✅ won't start (Docker: container exits, `api_key Field required`) |
| The key in any log, local and Docker | ✅ 0 times |

## Part 10: first deploy, to Kubernetes

Project rule: **$0**. A cloud machine big enough for Ollama is billed by the hour, so we deploy to a real Kubernetes cluster on the laptop instead (OrbStack's built-in one-node cluster). The files are the same kind a cloud cluster (EKS, GKE) takes; only the image location, the data volumes and the URL would change.

Files in `k8s/`:

- `deployment.yaml`: run 1 copy of the image, with:
  - probes on part 7's endpoints: **startup** (wait up to 150 s for the slow start), **liveness** `/health` (restart if stuck), **readiness** `/ready` (no traffic while Ollama is down);
  - `terminationGracePeriodSeconds: 60` (uvicorn needs 50 s to finish requests);
  - CPU/memory **requests and limits**;
  - `Recreate` strategy and 1 replica: SQLite memory can't be shared by two pods.
- `service.yaml`: a fixed address (`p06-agent:80`) in front of whichever pod is ready.
- `storage.yaml`: a **PersistentVolumeClaim** (2 Gi) for `checkpoints.sqlite` and the reranker cache, so they survive a new pod.
- `deploy.sh`: build the image, create the namespace `p06`, create the Secret from `.env`, apply the files, wait until ready. Safe to run again.

```bash
projects/p06-production-deploy/k8s/deploy.sh
```

```bash
kubectl -n p06 port-forward svc/p06-agent 8010:80
```

```bash
curl -X POST localhost:8010/chat -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" -d '{"question": "Does vitamin D reduce fracture risk?"}'
```

Useful commands: `kubectl -n p06 get pods`, `kubectl -n p06 logs deploy/p06-agent`, `kubectl -n p06 describe pod -l app=p06-agent` (events: probe failures, OOMKilled). Remove everything: `kubectl delete namespace p06`.

| Check | Result |
|---|---|
| `deploy.sh` | ✅ pod `1/1 Running` in ~50 s (startup probe waited for the agent to load) |
| `/health`, `/ready` through the Service | ✅ `ok`, `ready` |
| `/chat` without / with the key | ✅ 401 / 200 `VERDICT: SUPPORT` with citations, ~40 s |
| JSON logs: `kubectl logs` | ✅ same lines as Docker; the key 0 times |
| Process stops (SIGTERM to PID 1) | ✅ graceful shutdown line, then Kubernetes restarted the container (`RESTARTS 1`) |
| Pod deleted | ✅ a new pod Ready in ~25 s, no command needed |
| Conversation after the new pod | ✅ 14 checkpoints of the thread still on the disk; the model saw the earlier question |
| First try | ❌ Kubernetes refused `hostPath` with `..` in it; fixed with full paths filled in by `deploy.sh` |

Not tested: readiness with Ollama down (it's your shared Ollama); the same logic was checked in part 7.

**What a cloud deploy would add** (when there's a free option): push the image to a registry (ECR), the secret in a secret manager, the data in a managed vector DB and conversations in a managed database instead of the Mac's folders, then more than 1 replica.

## Part 10b: retry, backoff, jitter, idempotency

Two sides of one problem: networks fail for a moment, and someone tries again.

**Our server retries the model** (`resilience.py`, LangChain's `ModelRetryMiddleware`, added in `build_agent`):
- Only temporary errors: can't connect, timeout, HTTP 429/500/502/503/504. "Model not found" fails at once.
- Waits about 1 s, 2 s, 4 s (**exponential backoff**, max 10 s), each moved by ±25% (**jitter**), so many clients don't retry at the same moment.
- `MODEL_MAX_RETRIES=3` (4 tries in total). All of them count inside `REQUEST_TIMEOUT_S`.
- After the last try the error goes up to our 500 with `request_id` (`on_failure="error"`), instead of being saved in the thread as the "answer".
- Safe because a model call changes nothing. Tools that change things are not retried.

**The client retries us** (`idempotency.py`, `/chat` only): the client sends `Idempotency-Key: <uuid>`, and the same key when it retries.

| Same key, and... | Server answers |
|---|---|
| the first request finished | the saved answer, `Idempotent-Replayed: true`, the agent doesn't run |
| the first request is still running | 409 `still running` |
| a different body | 422 `already used for a different request` |
| the first request failed | runs again (failed keys are forgotten) |

Kept in memory per caller for `IDEMPOTENCY_TTL_S` (1 h). With more than 1 replica it must move to Redis or a database. `/chat/stream` doesn't support it: a stream can't be replayed simply.

```bash
curl -X POST localhost:8000/chat -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" -H "Idempotency-Key: $(uuidgen)" -d '{"question": "Does vitamin D reduce fracture risk?"}'
```

| Check | Result |
|---|---|
| Ollama down (closed port) | ✅ 4 tries, waits ~1 s, ~2 s, ~4 s; `model call failed` WARNING each time; then 500 with `request_id` after ~7 s |
| Ollama back after 2 s (a small TCP forwarder started late) | ✅ 2 failed tries, then 200 `VERDICT: SUPPORT` |
| Key A, same request again while it runs | ✅ 409 |
| Key A again after it finished | ✅ same body, in 33 ms (vs ~20 s), `idempotent-replayed: true`, log `chat replayed` |
| Key A with another question | ✅ 422 |
| Key B fails (Ollama down), then retried | ✅ 500, then 200: it ran again |

## Part 13: monitoring

Logs show one request; **metrics** show the whole picture over time, and **alerts** tell you when it breaks, before a user does. All local, $0.

- `monitoring.py` + `GET /metrics`: request count by route and status, request duration (histogram), failed model calls. Prometheus' text format, no key (counts only).
- `k8s/prometheus.yaml`: Prometheus in the `p06` namespace, scraping every 15 s, with 4 alert rules: `AgentDown`, `HighErrorRate` (>10% 5xx), `SlowChat` (/chat p95 > 30 s), `ModelFailing` (>3 failed model calls in 5 min). A headless Service lets it scrape the pod even when it's not ready.
- Langfuse traces (`run_config`): session = thread id, `request_id` in the metadata, tag `p06-api`. From a log line's `request_id` you can find the trace. Needs `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` in `.env` (from the Langfuse UI at http://localhost:3000, `make langfuse-up`); `deploy.sh` puts them in the Secret.

```bash
kubectl -n p06 port-forward svc/prometheus 9091:9090
```

Then open http://localhost:9091: **Status → Targets** (is the agent scraped), **Alerts** (what's firing), **Query** e.g. `sum by (status) (rate(http_requests_total[5m]))`.

| Check | Result |
|---|---|
| `/metrics` after a chat and a random URL | ✅ `http_requests_total{path="/chat",status="200"} 1`, `{path="other",status="404"} 1` |
| Prometheus target | ✅ `p06-agent-metrics:8000` `up` |
| Normal traffic | ✅ all 4 rules `inactive` |
| `OLLAMA_HOST` set to a closed port, 3 chats | ✅ pod `0/1` (readiness), 500s; after 1 min `HighErrorRate` and `ModelFailing` **firing**, while `AgentDown` stays inactive (still scraped while not ready) |
| Agent scaled to 0 replicas | ✅ `AgentDown` **firing** |
| `deploy.sh` again | ✅ back to normal |
| Langfuse trace with session and request_id | ⚠️ not verified: keys are in `.env` and deployed (v3), but the project ended before a trace was checked |

## Results

| Metric | Value | Notes |
|---|---|---|
| Image size | 2.25 GB | was 10.2 GB before CPU-only torch (part 4b) |
| Startup | ~10-50 s | MCP server, BM25 index, reranker; Kubernetes' startup probe allows 150 s |
| `/chat` latency | ~8-40 s | llama3.2 on CPU via Ollama; the 60 s timeout returns 504 |
| Idempotent replay | 33 ms | vs ~20 s for a real run (part 10b) |
| Recovery | ~25 s | a deleted pod is replaced and ready without any command (part 10) |
| Alerts | 3 of 4 seen firing | `HighErrorRate`, `ModelFailing`, `AgentDown`; `SlowChat` not triggered |
| Cost | $0 | everything local: OrbStack Kubernetes, Ollama, Langfuse, Prometheus |

Skipped: part 5 (reverted), parts 11-12 (CI/CD with an eval gate, rollouts and rollback).
