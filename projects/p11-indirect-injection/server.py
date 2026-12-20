"""p11 as a web API: POST /chat/stream answers with the same SSE contract as p06.

Run: API_KEY=<16+ chars> uvicorn server:app --port 8003
"""

import json
import os
import secrets
import uuid
from typing import Annotated

from agent import agent
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.messages import AIMessageChunk
from pydantic import BaseModel, Field

API_KEY = os.environ["API_KEY"]
bearer = HTTPBearer(auto_error=False)
app = FastAPI(title="p11 indirect injection API")


def require_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(), API_KEY.encode()
    ):
        raise HTTPException(401, "missing or wrong API key", headers={"WWW-Authenticate": "Bearer"})


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=100)


@app.post("/chat/stream", dependencies=[Depends(require_api_key)])
async def chat_stream(body: ChatRequest) -> StreamingResponse:
    async def events():
        yield f"data: {json.dumps({'thread_id': body.thread_id})}\n\n"
        async for token, meta in agent.astream(
            {"messages": [{"role": "user", "content": body.question}]},
            stream_mode="messages",
        ):
            # Only the model's text; tool calls and tool results have no text to show.
            if (
                isinstance(token, AIMessageChunk)
                and isinstance(meta, dict)
                and meta.get("langgraph_node") == "model"
                and token.text
            ):
                yield f"data: {json.dumps({'token': token.text})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
