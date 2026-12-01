"""The agent as a web API.

Part 1: GET / answers "hello world".
Part 2: POST /chat sends a question to the agent and returns its answer.
Part 3: thread_id gives each conversation its own memory; POST /chat/stream sends the answer
        token by token (Server-Sent Events).
Part 6: settings come from environment variables (config.py) and are shown at startup.
Part 7: GET /health (is the process alive?) and GET /ready (can it answer right now?);
        on SIGTERM, uvicorn finishes open requests before stopping.
Part 8: logs are JSON lines on stdout (structlog, json_logs.py); one line per request, and
        every line logged during a request carries its request ID.
Part 9: /chat and /chat/stream need an API key ("Authorization: Bearer <key>"), are
        rate-limited per key (slowapi, security.py), cap the question's length, and give up
        after REQUEST_TIMEOUT_S.
Part 10b: failed model calls are retried with backoff and jitter (resilience.py); /chat accepts an
        Idempotency-Key header, so a client's retry doesn't run the question twice.
Part 13: GET /metrics for Prometheus (monitoring.py); Langfuse traces carry the thread and
        request ID.

Run and try: see "Run" in README.md.
"""

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
import idempotency
import structlog
from config import settings
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from json_logs import setup_logging
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from mcp import Client
from mcp_tools import load_tools
from monitoring import LATENCY, REQUESTS, metrics_text
from pydantic import BaseModel, Field
from rag_agent_v8 import MCP_SERVER, ask_routed, build_agent, open_cache, run_config
from security import RATE_LIMIT, caller_id, limiter, require_api_key
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

# Part 8: set up logging first, so our log lines after this are JSON.
setup_logging(settings.log_level)
# structlog logger: logger.info("event", key=value, ...); each key becomes a JSON field.
logger = structlog.get_logger()


# --- Startup and shutdown ---------------------------------------------------------------------
# Code before `yield` runs once when the server starts; code after it runs once when it stops.
# Starting the MCP server and loading the retriever is slow, so we do it once here, not on
# every request. The agent is kept on app.state so every request can reach it.
# The checkpointer saves each conversation in a SQLite file, keyed by thread_id.
# Part 6: print the settings this server really runs with. SecretStr fields show '**********',
# so this is safe to send to logs. A wrong value is the first thing to check when a deploy fails.
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("settings", settings=settings.model_dump(mode="json"))
    async with (
        Client(MCP_SERVER) as client,
        AsyncSqliteSaver.from_conn_string(settings.checkpoint_db) as checkpointer,
    ):
        tools = await load_tools(client)
        app.state.agent = build_agent(tools, checkpointer, with_reports=False)
        # p08 part 7: one agent per model the router can pick (they share the checkpointer,
        # so a thread can move between models). /chat/stream still uses app.state.agent.
        app.state.agents = {settings.ollama_model: app.state.agent}
        if settings.router_enabled:
            large = settings.ollama_model_large
            app.state.agents[large] = build_agent(
                tools, checkpointer, with_reports=False, model=large
            )
        # p08 part 2: the semantic cache in front of /chat (None = off).
        app.state.cache = open_cache()
        logger.info("startup complete: ready for requests")
        yield
        # Part 7: we get here only after uvicorn got SIGTERM (or Ctrl+C), stopped taking new
        # connections and let the open requests finish. Leaving the `async with` closes the
        # MCP server and the SQLite file cleanly, so no conversation is half-written.
        logger.info("shutdown: open requests finished, closing MCP and checkpointer")


app = FastAPI(title="RAG agent API", lifespan=lifespan)
# Part 9: slowapi finds its limiter on app.state; when a caller is over the limit it raises
# RateLimitExceeded, and slowapi's handler turns that into a 429 with Retry-After.
app.state.limiter = limiter
# (slowapi's handler is typed for RateLimitExceeded only; Starlette expects any Exception.)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # pyright: ignore[reportArgumentType]


# --- Part 8: one log line per request -----------------------------------------------------------
# A middleware wraps every request: code before call_next runs before the endpoint, code after
# it runs once the endpoint returned.
# - request_id: a short id per request, sent back in the X-Request-ID header, so a user's error
#   report ("request 3f2a...") leads straight to its log lines. If a load balancer in front
#   already set one, we keep it, so one id follows the request end to end.
# - bind_contextvars: from here until the request ends, every structlog line we log gets
#   request_id and path, without passing them around. contextvars are per request, so
#   two requests at the same time don't mix up their ids.
# - duration_ms: how long the request took. For /chat/stream this is until the first byte;
#   the stream itself goes on after.
# - We don't log the question: it can hold personal data, and logs are kept and read widely.
# - Health checks come every few seconds, so they're DEBUG: hidden unless LOG_LEVEL=DEBUG.
@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])[:64]
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id, path=request.url.path)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # The endpoint crashed: log the full error once, here (request_id is added for us).
        # The caller gets only the request_id, never the traceback (it can reveal code, paths).
        logger.exception("request failed", method=request.method, status=500, duration_ms=ms(start))
        response = JSONResponse(
            {"error": "internal error", "request_id": request_id}, status_code=500
        )
    else:
        level = logging.DEBUG if request.url.path in ("/health", "/ready") else logging.INFO
        logger.log(
            level,
            "request",
            method=request.method,
            status=response.status_code,
            duration_ms=ms(start),
        )
    response.headers["X-Request-ID"] = request_id
    # Part 13: count it for /metrics. The route template ("/chat"), not the raw URL: a bot trying
    # 10,000 random URLs would otherwise make 10,000 series. Unknown URLs share "other".
    route = request.scope.get("route")
    path = route.path if route else "other"
    REQUESTS.labels(path=path, status=str(response.status_code)).inc()
    LATENCY.labels(path=path).observe(time.perf_counter() - start)
    return response


def ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


# --- Request and response shapes --------------------------------------------------------------
# FastAPI checks every request body against ChatRequest. A body without "question" is
# rejected with a 422 error before our code runs.
# No thread_id in the request = a new conversation. The server makes a new id and sends it
# back; the client sends it again with the next question to continue the same conversation.
# Part 9: max_length caps what one request can cost: a 1 MB "question" would fill the
# model's context and run for minutes. Too long = 422, before the agent runs.
class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=100)


class ChatResponse(BaseModel):
    answer: str
    thread_id: str


# --- Endpoints --------------------------------------------------------------------------------
@app.get("/")
def hello() -> dict[str, str]:
    return {"message": "hello world"}


# --- Part 7: health checks ------------------------------------------------------------------------
# The platform (Docker, Cloud Run, Kubernetes) calls these every few seconds. Two questions:
# - /health, "liveness": is the process alive and answering? If not, restart it. Keep it
#   cheap and never check other services here: if Ollama is down, a restart won't fix it.
# - /ready, "readiness": can it answer a real question right now? If not, send traffic to
#   another copy for now, but don't restart. Here: Ollama must be reachable.
# uvicorn takes requests only after the lifespan startup above finished, so if either answers,
# the agent is already loaded.
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    try:
        # Ollama's "list models" endpoint: fast, and fails if Ollama is down. Short timeout: a
        # health check that hangs is as bad as one that fails.
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(f"{settings.ollama_host}api/tags")
            response.raise_for_status()
    except httpx.HTTPError as error:
        # 503 = "Service Unavailable": the standard "not now, try later" status.
        return JSONResponse(
            {"status": "not ready", "reason": f"Ollama: {type(error).__name__}"}, status_code=503
        )
    return {"status": "ready"}


# Part 13: Prometheus fetches this every 15 s. Open like /health: Prometheus has no key. It shows
# only counts and timings, no questions or answers; in a real setup it's reached only from
# inside the cluster, never through the public URL.
@app.get("/metrics")
def metrics() -> Response:
    body, content_type = metrics_text()
    return Response(body, media_type=content_type)


# Part 9, in the order they run:
# 1. dependencies=[Depends(require_api_key)]: the Authorization header must hold the key (401).
# 2. @limiter.shared_limit(...): slowapi counts this caller's requests (429 when over).
#    "shared" + scope="chat": /chat and /chat/stream share one counter. With plain
#    @limiter.limit each endpoint counts on its own, so a caller would get the limit twice.
#    slowapi needs the endpoint to take `request: Request` (to find the caller) and
#    `response: Response` (to add the X-RateLimit-* headers); the JSON body is now `body`.
# /, /health and /ready stay open: the platform calls them without a key.
# Timeout: if the agent is still working after REQUEST_TIMEOUT_S, it's stopped and the caller
# gets 504 ("Gateway Timeout"), instead of waiting forever while the request holds a worker.
#
# Part 10b: optional "Idempotency-Key" header (idempotency.py). Keys are kept per caller, so
# one caller can never get another caller's saved answer. The fingerprint is the body as the
# client sent it (exclude_unset: without the thread_id the server made up, which is new on
# every request). A run that fails is forgotten, so the client's retry really runs again.
@app.post("/chat", dependencies=[Depends(require_api_key)])
@limiter.shared_limit(RATE_LIMIT, scope="chat")
async def chat(request: Request, response: Response, body: ChatRequest) -> ChatResponse:
    key = request.headers.get("Idempotency-Key")
    if key:
        key = f"{caller_id(request)}:{key[:100]}"
        body_fingerprint = idempotency.fingerprint(body.model_dump_json(exclude_unset=True))
        saved = idempotency.get(key)
        if saved is not None:
            if saved.fingerprint != body_fingerprint:
                raise HTTPException(422, "Idempotency-Key was already used for a different request")
            if saved.response is None:
                raise HTTPException(409, "a request with this Idempotency-Key is still running")
            logger.info("chat replayed", thread_id=saved.response["thread_id"])
            response.headers["Idempotent-Replayed"] = "true"
            return ChatResponse(**saved.response)
        idempotency.start(key, body_fingerprint)
    try:
        async with asyncio.timeout(settings.request_timeout_s):
            answer, cache_status, model = await ask_routed(
                app.state.agents,
                app.state.cache,
                body.question,
                # Part 3: the tenant is the API key (hashed). Callers never share answers.
                tenant=caller_id(request),
                thread_id=body.thread_id,
            )
    except TimeoutError:
        if key:
            idempotency.forget(key)
        logger.warning("chat timed out", thread_id=body.thread_id)
        raise HTTPException(504, f"no answer within {settings.request_timeout_s:g} s") from None
    except Exception:
        if key:
            idempotency.forget(key)
        raise
    # request_id is added by bind_contextvars in the middleware. Sizes only, not the text.
    logger.info(
        "chat answered", thread_id=body.thread_id, answer_chars=len(answer), cache=cache_status
    )
    # p08 part 2: tell the caller (and us, in curl) whether the answer came from the cache.
    # Part 4: hit / miss / bypass / off.
    response.headers["X-Cache"] = cache_status
    # Part 7: which model answered (or whose cached answer this is).
    response.headers["X-Model"] = model
    result = ChatResponse(answer=answer, thread_id=body.thread_id)
    if key:
        idempotency.finish(key, result.model_dump())
    return result


# Streaming: instead of one JSON at the end, the response stays open and the server writes
# small events as they happen. SSE format: each event is a line "data: <text>" plus a blank line.
# We send three kinds: the thread_id first, then one event per token, then "[DONE]".
# Part 9: same key check, limit and timeout as /chat. The 200 status was already sent with the
# first event, so a timeout can't become a 504 here: we send an "error" event instead.
@app.post("/chat/stream", dependencies=[Depends(require_api_key)])
@limiter.shared_limit(RATE_LIMIT, scope="chat")
async def chat_stream(request: Request, body: ChatRequest) -> StreamingResponse:
    async def events():
        yield f"data: {json.dumps({'thread_id': body.thread_id})}\n\n"
        try:
            async with asyncio.timeout(settings.request_timeout_s):
                async for token, meta in app.state.agent.astream(
                    {"messages": [{"role": "user", "content": body.question}]},
                    config=run_config(body.thread_id),
                    stream_mode="messages",
                ):
                    # Only the model's text. Tool calls have no text; tool results come from
                    # another node.
                    if meta.get("langgraph_node") == "model" and token.text:
                        yield f"data: {json.dumps({'token': token.text})}\n\n"
        except TimeoutError:
            logger.warning("chat stream timed out", thread_id=body.thread_id)
            yield f"data: {json.dumps({'error': 'timeout'})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
