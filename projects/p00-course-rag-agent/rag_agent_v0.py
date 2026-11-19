"""The course RAG agent, rewritten for LangChain/LangGraph 1.x (the "after" version).

Behaviour matches RAG_Agent.py: same PDF, chunking, Chroma store, retriever tool and prompt.
What changed is how the agent is built:

- The hand-written StateGraph (llm node, tool node, should_continue, edges) is replaced by
  `create_agent`, which builds the same model -> tools -> model loop on top of LangGraph.
- No `bind_tools`, no tools_dict, no manual ToolMessage building: the agent's tool node does
  that, including the "unknown tool name" case.
- The system prompt is passed once via `system_prompt` instead of being prepended in a node.
- Cross-cutting behaviour lives in middleware:
    * `log_tool_calls` (wrap_tool_call) replaces the prints that were inside take_action.
    * `ModelCallLimitMiddleware` stops a run that keeps calling the model (the original loop
      had no upper bound).

The known issues listed in README.md (non-idempotent ingestion, no memory, etc.) are kept on
purpose; they are fixed in later projects.
"""

import os
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ToolCallRequest,
    wrap_tool_call,
)
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.types import Command

load_dotenv()

HERE = os.path.dirname(os.path.abspath(__file__))

MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2")  # must support tool calling
EMBED_MODEL_NAME = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
PDF_PATH = os.path.join(HERE, "..", "..", "data", "documents", "rag_sandbox_test_manual.pdf")
PERSIST_DIRECTORY = os.path.join(HERE, "chroma_db")
COLLECTION_NAME = "stock_market"

SYSTEM_PROMPT = """
You are an intelligent AI assistant who answers questions about Stock Market Performance in 2024 based on the PDF document loaded into your knowledge base.
Use the retriever tool available to answer questions about the stock market performance data. You can make multiple calls if needed.
If you need to look up some information before asking a follow up question, you are allowed to do that!
Please always cite the specific parts of the documents you use in your answers.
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
vectorstore = Chroma.from_documents(
    documents=pages_split,
    embedding=OllamaEmbeddings(model=EMBED_MODEL_NAME),
    persist_directory=PERSIST_DIRECTORY,
    collection_name=COLLECTION_NAME,
)
print("Created ChromaDB vector store!")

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


# ---------------------------------------------------------------- middleware (new)


@wrap_tool_call
def log_tool_calls(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    """Log every tool call and the size of its result, around the real execution."""
    call = request.tool_call
    query = call["args"].get("query", "No query provided")
    print(f"Calling Tool: {call['name']} with query: {query}")
    result = handler(request)
    if isinstance(result, ToolMessage):
        print(f"Result length: {len(str(result.content))}")
    return result


# ---------------------------------------------------------------- agent (new)

# Annotated as AgentMiddleware[Any, Any]: each middleware is generic over its own state type
# (ModelCallLimitMiddleware uses ModelCallLimitState), and the type parameter is invariant, so
# without this the type checker can't unify the list and reports "no overloads match".
middleware: list[AgentMiddleware[Any, Any]] = [
    log_tool_calls,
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
        result = rag_agent.invoke({"messages": [{"role": "user", "content": user_input}]})
        print("\n=== ANSWER ===")
        print(result["messages"][-1].content)


if __name__ == "__main__":
    running_agent()
