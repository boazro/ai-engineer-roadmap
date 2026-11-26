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

Run and try: see "Run" in README.md.
"""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
import structlog
from config import settings
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from json_logs import setup_logging
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from mcp import Client
from mcp_tools import load_tools
from pydantic import BaseModel, Field
from rag_agent_v6 import MCP_SERVER, ask, build_agent, run_config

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
        logger.info("startup complete: ready for requests")
        yield
        # Part 7: we get here only after uvicorn got SIGTERM (or Ctrl+C), stopped taking new
        # connections and let the open requests finish. Leaving the `async with` closes the
        # MCP server and the SQLite file cleanly, so no conversation is half-written.
        logger.info("shutdown: open requests finished, closing MCP and checkpointer")


app = FastAPI(title="RAG agent API", lifespan=lifespan)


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
    return response


def ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


# --- Request and response shapes --------------------------------------------------------------
# FastAPI checks every request body against ChatRequest. A body without "question" is
# rejected with a 422 error before our code runs.
# No thread_id in the request = a new conversation. The server makes a new id and sends it
# back; the client sends it again with the next question to continue the same conversation.
class ChatRequest(BaseModel):
    question: str
    thread_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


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


@app.post("/chat")
async def chat(request: ChatRequest) -> ChatResponse:
    answer = await ask(app.state.agent, request.question, thread_id=request.thread_id)
    # request_id is added by bind_contextvars in the middleware. Sizes only, not the text.
    logger.info("chat answered", thread_id=request.thread_id, answer_chars=len(answer))
    return ChatResponse(answer=answer, thread_id=request.thread_id)


# Streaming: instead of one JSON at the end, the response stays open and the server writes
# small events as they happen. SSE format: each event is a line "data: <text>" plus a blank line.
# We send three kinds: the thread_id first, then one event per token, then "[DONE]".
@app.post("/chat/stream")
async def chat_stream(request: ChatRequest) -> StreamingResponse:
    async def events():
        yield f"data: {json.dumps({'thread_id': request.thread_id})}\n\n"
        async for token, meta in app.state.agent.astream(
            {"messages": [{"role": "user", "content": request.question}]},
            config=run_config(request.thread_id),
            stream_mode="messages",
        ):
            # Only the model's text. Tool calls have no text; tool results come from another node.
            if meta.get("langgraph_node") == "model" and token.text:
                yield f"data: {json.dumps({'token': token.text})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
