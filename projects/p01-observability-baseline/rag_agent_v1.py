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
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
)
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.tools import tool
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langfuse import get_client
from langfuse.langchain import CallbackHandler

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

retriever = vectorstore.as_retriever(search_type="similarity", search_kwargs={"k": 5})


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
