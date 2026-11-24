"""p03 MCP server: exposes the p02 SciFact retriever (hybrid + rerank) as a standard MCP tool.

Step 2: the `search_papers` tool. The retriever is loaded once, when the server starts
(lifespan), and every call reuses it.

Run (stdio, the transport Claude Desktop uses):
    uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/mcp_server.py
"""

import contextlib
import sys
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel, Field

MAX_RESULTS = 10  # hybrid_rerank returns its top 10; we never return more than that


@dataclass
class Retriever:
    """What the lifespan loads once and every tool call shares."""

    search: Callable[[str], list[str]]  # query -> doc_ids, best first
    doc_text: dict[str, str]  # doc_id -> "title\ntext"


@contextlib.asynccontextmanager
async def lifespan(_server: MCPServer) -> AsyncIterator[Retriever]:
    with contextlib.redirect_stdout(sys.stderr):
        from eval_retrieval import doc_text, hybrid_rerank

    yield Retriever(search=hybrid_rerank, doc_text=doc_text)


server = MCPServer(
    name="course-rag",
    instructions=(
        "Search a corpus of ~5k scientific paper abstracts (SciFact: biomedical research). "
        "Use search_papers to find evidence for or against a scientific claim. "
        "Cite results by their doc_id."
    ),
    lifespan=lifespan,
    log_level="WARNING",
)


# The return type is a pydantic model, so the tool gets an output schema and returns
# structured data (structuredContent) next to the plain-text version. A client can read the
# fields directly instead of parsing text.
class Paper(BaseModel):
    doc_id: str = Field(description="SciFact document ID. Cite as [doc:<doc_id>].")
    rank: int = Field(description="1 = most relevant")
    title: str
    abstract: str


class SearchResult(BaseModel):
    query: str
    papers: list[Paper]


@server.tool(title="Search scientific papers")
def search_papers(
    query: Annotated[
        str,
        Field(description="A claim or question in plain English, e.g. 'aspirin lowers BP'"),
    ],
    ctx: Context[Retriever, Any],
    max_results: Annotated[
        int, Field(ge=1, le=MAX_RESULTS, description="Papers to return, 1-10. Leave out for 5.")
    ] = 5,
) -> SearchResult:
    """Search a corpus of biomedical research abstracts (SciFact) and return the most relevant ones.

    Uses hybrid search (dense embeddings + BM25 keywords) followed by a cross-encoder reranker.
    Each result has a doc_id; cite it as [doc:<doc_id>].
    """
    retriever = ctx.request_context.lifespan_context
    doc_ids = retriever.search(query)[:max_results]
    papers = []
    for rank, doc_id in enumerate(doc_ids, start=1):
        title, _, abstract = retriever.doc_text[doc_id].partition("\n")
        papers.append(Paper(doc_id=doc_id, rank=rank, title=title, abstract=abstract))
    return SearchResult(query=query, papers=papers)


if __name__ == "__main__":
    server.run("stdio")
