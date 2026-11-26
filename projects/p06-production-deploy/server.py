"""The agent as a web API.

Part 1: GET / answers "hello world".
Part 2: POST /chat sends a question to the agent and returns its answer.

Run and try: see "Run" in README.md.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from mcp import Client
from mcp_tools import load_tools
from pydantic import BaseModel
from rag_agent_v6 import MCP_SERVER, ask, build_agent


# --- Startup and shutdown ---------------------------------------------------------------------
# Code before `yield` runs once when the server starts; code after it runs once when it stops.
# Starting the MCP server and loading the retriever is slow, so we do it once here, not on
# every request. The agent is kept on app.state so every request can reach it.
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with Client(MCP_SERVER) as client:
        tools = await load_tools(client)
        app.state.agent = build_agent(tools)  # no checkpointer, no store: no memory yet
        yield


app = FastAPI(title="RAG agent API", lifespan=lifespan)


# --- Request and response shapes --------------------------------------------------------------
# FastAPI checks every request body against ChatRequest. A body without "question" is
# rejected with a 422 error before our code runs.
class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    answer: str


# --- Endpoints --------------------------------------------------------------------------------
@app.get("/")
def hello() -> dict[str, str]:
    return {"message": "hello world"}


@app.post("/chat")
async def chat(request: ChatRequest) -> ChatResponse:
    answer = await ask(app.state.agent, request.question)
    return ChatResponse(answer=answer)
