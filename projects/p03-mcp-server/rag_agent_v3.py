"""The course RAG agent, rewritten for LangChain/LangGraph 1.x (the "after" version).

Behaviour matches RAG_Agent.py: same PDF, chunking, Chroma store, retriever tool and prompt.
What changed is how the agent is built:

- The hand-written StateGraph (llm node, tool node, should_continue, edges) is replaced by
  `create_agent`, which builds the same model -> tools -> model loop on top of LangGraph.
- No `bind_tools`, no tools_dict, no manual ToolMessage building: the agent's tool node does
  that, including the "unknown tool name" case.
- The system prompt is passed once via `system_prompt` instead of being prepended in a node.
- Cross-cutting behaviour lives in middleware:
    * p01 removed the `log_tool_calls` print middleware: Langfuse traces record every tool call
      with its full input and output.
    * `ModelCallLimitMiddleware` stops a run that keeps calling the model (the original loop
      had no upper bound).

p01 also makes ingestion idempotent (deterministic chunk IDs). The other known issues listed in
p00's README (no memory, etc.) are kept on purpose; they are fixed in later projects.
"""

import hashlib
import os
import re
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
)
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

load_dotenv()

# p01: Langfuse tracing. Keys and host come from .env (LANGFUSE_PUBLIC_KEY / SECRET_KEY / HOST).
# The handler hooks into LangChain callbacks, so every model, tool and retriever step becomes a
# span in one trace per question. No other code has to change.
langfuse_handler = CallbackHandler()

HERE = os.path.dirname(os.path.abspath(__file__))

MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2")  # must support tool calling
EMBED_MODEL_NAME = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
PDF_PATH = os.path.join(HERE, "..", "..", "data", "documents", "rag_sandbox_test_manual.pdf")
PERSIST_DIRECTORY = os.path.join(HERE, "chroma_db")
COLLECTION_NAME = "stock_market"

# p01: the course prompt described a "Stock Market Performance in 2024" PDF, but the document is
# Aetheris Autonomous Systems' company manual, so the model sometimes judged questions off-topic
# and answered without searching. See README.md "Prompt fix" for the before/after results.
SYSTEM_PROMPT = """
You answer questions about Aetheris Autonomous Systems using its company manual (company overview, products, finances, HR policies, safety protocols).
Always call the retriever tool before answering. Call it again with a different query if the first results don't cover every part of the question.
Answer only from the retrieved text. If the answer is not there, say that the document does not contain this information.
Cite the section you used.
"""  # noqa: E501


# ---------------------------------------------------------------- ingestion (unchanged)

if not os.path.exists(PDF_PATH):
    raise FileNotFoundError(f"PDF file not found: {PDF_PATH}")

pages = PyPDFLoader(PDF_PATH).load()
print(f"PDF has been loaded and has {len(pages)} pages")

pages_split = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200).split_documents(
    pages
)

os.makedirs(PERSIST_DIRECTORY, exist_ok=True)
vectorstore = Chroma(
    embedding_function=OllamaEmbeddings(model=EMBED_MODEL_NAME),
    persist_directory=PERSIST_DIRECTORY,
    collection_name=COLLECTION_NAME,
)
# p01: idempotent ingestion. Each chunk's ID is a hash of its page + text, and Chroma upserts by
# ID, so running the script again overwrites the same chunks instead of adding duplicates
# (duplicates would fill the top-5 with copies and distort recall@5).
chunk_ids = [
    hashlib.sha256(f"{doc.metadata.get('page')}:{doc.page_content}".encode()).hexdigest()
    for doc in pages_split
]
vectorstore.add_documents(pages_split, ids=chunk_ids)
print(f"ChromaDB vector store ready: {vectorstore._collection.count()} chunks")  # pyright: ignore[reportPrivateUsage]

# p02: hybrid + rerank, the best row of the SciFact ablation (see README). Dense and BM25 each
# return their top 20 chunks, RRF fuses the two lists by rank, and the cross-encoder re-orders
# the fused list and keeps the top 5. Same output as before (5 Documents), so the tool and
# eval.py don't change.
CANDIDATES = 20
TOP_K = 5
RRF_K = 60

chunk_by_id = dict(zip(chunk_ids, pages_split, strict=True))


def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


bm25_index = BM25Okapi([tokenize(doc.page_content) for doc in pages_split])
reranker = CrossEncoder("BAAI/bge-reranker-base")


def hybrid_rerank_search(query: str) -> list[Document]:
    dense_hits = vectorstore.similarity_search(query, k=min(CANDIDATES, len(chunk_ids)))
    dense_ids = [d.id for d in dense_hits if d.id]  # Chroma always sets id; the type allows None
    bm25_scores = bm25_index.get_scores(tokenize(query))
    bm25_ids = [chunk_ids[i] for i in sorted(range(len(chunk_ids)), key=lambda i: -bm25_scores[i])]

    fused: dict[str, float] = {}
    for ranked in (dense_ids, bm25_ids[:CANDIDATES]):
        for rank, chunk_id in enumerate(ranked, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1 / (RRF_K + rank)
    candidates = sorted(fused, key=lambda c: -fused[c])[:CANDIDATES]

    scores = reranker.predict([(query, chunk_by_id[c].page_content) for c in candidates])
    ranked = sorted(zip(candidates, scores, strict=True), key=lambda pair: -pair[1])
    return [chunk_by_id[c] for c, _ in ranked[:TOP_K]]


# RunnableLambda gives the function the same .invoke() as a LangChain retriever, so the tool and
# eval.py's recall@5 call it exactly as they called the old dense retriever.
retriever = RunnableLambda(hybrid_rerank_search)


# ---------------------------------------------------------------- tool (unchanged)


@tool
def retriever_tool(query: str) -> str:
    """
    This tool searches and returns the information from the RAG sandbox test manual document.
    """
    docs = retriever.invoke(query)
    if not docs:
        return "I found no relevant information in the RAG sandbox test manual document."
    return "\n\n".join(f"Document {i + 1}:\n{doc.page_content}" for i, doc in enumerate(docs))


# ---------------------------------------------------------------- agent (new)

# Annotated as AgentMiddleware[Any, Any]: each middleware is generic over its own state type
# (ModelCallLimitMiddleware uses ModelCallLimitState), and the type parameter is invariant, so
# without this the type checker can't unify the list and reports "no overloads match".
middleware: list[AgentMiddleware[Any, Any]] = [
    # At most 10 model calls per question; then end the run gracefully.
    ModelCallLimitMiddleware(run_limit=10, exit_behavior="end"),
]

rag_agent = create_agent(
    model=ChatOllama(model=MODEL_NAME, temperature=0),
    tools=[retriever_tool],
    system_prompt=SYSTEM_PROMPT,
    middleware=middleware,
)


def running_agent() -> None:
    print("\n=== RAG AGENT (LangChain 1.x) ===")
    while True:
        user_input = input("\nWhat is your question: ")
        if user_input.lower() in ["exit", "quit"]:
            break
        result = rag_agent.invoke(
            {"messages": [{"role": "user", "content": user_input}]},
            config={"callbacks": [langfuse_handler]},
        )
        print("\n=== ANSWER ===")
        print(result["messages"][-1].content)
    # Traces are sent in the background; flush so the last ones aren't lost on exit.
    get_client().flush()


if __name__ == "__main__":
    running_agent()
