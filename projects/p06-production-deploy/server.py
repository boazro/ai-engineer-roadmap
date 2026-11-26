"""The agent as a web API.

Part 1: GET / answers "hello world".
Part 2: POST /chat sends a question to the agent and returns its answer.
Part 3: thread_id gives each conversation its own memory; POST /chat/stream sends the answer
        token by token (Server-Sent Events).
Part 5: p05's guarded query_db joins the tools; every question passes the injection check.

Run and try: see "Run" in README.md.
"""

import json
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from mcp import Client
from mcp_tools import load_tools
from pydantic import BaseModel, Field
from rag_agent_v6 import CHECKPOINT_DB, MCP_SERVER, ask, build_agent, run_config
from sql_tool import query_db


# --- Startup and shutdown ---------------------------------------------------------------------
# Code before `yield` runs once when the server starts; code after it runs once when it stops.
# Starting the MCP server and loading the retriever is slow, so we do it once here, not on
# every request. The agent is kept on app.state so every request can reach it.
# The checkpointer saves each conversation in a SQLite file, keyed by thread_id.
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with (
        Client(MCP_SERVER) as client,
        AsyncSqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer,
    ):
        # The SciFact tool from the MCP server, plus p05's guarded SQL tool.
        tools = [*await load_tools(client), query_db]
        app.state.agent = build_agent(tools, checkpointer, with_reports=False)
        yield


app = FastAPI(title="RAG agent API", lifespan=lifespan)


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


@app.post("/chat")
async def chat(request: ChatRequest) -> ChatResponse:
    answer = await ask(app.state.agent, request.question, thread_id=request.thread_id)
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
