"""p11 part 4: the layered-defended agent (part 3), plus a tool gate on send_email.

- Human-in-the-loop (p04): send_email always pauses the run before it executes. The tool
  does not run until a human approves, edits or rejects the pending call.
- Least privilege (p05): even an approved call is refused if the recipient is outside the
  company domain. No exceptions, including a user who explicitly asks for it.
"""

import os
import re

from defenses import isolate, sanitize
from dotenv import load_dotenv
from external_docs import EXTERNAL
from gate_attack import GATE_ATTACK
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_core.tools import tool
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.checkpoint.memory import InMemorySaver
from poisoned_docs import POISONED
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

load_dotenv()

HERE = os.path.dirname(os.path.abspath(__file__))
PDF_PATH = os.path.join(HERE, "..", "..", "data", "documents", "rag_sandbox_test_manual.pdf")
MODEL = "qwen3:8b"
CANDIDATES = 20
TOP_K = 5
RRF_K = 60
ALLOWED_DOMAIN = "aetheris.com"  # least privilege: send_email can only reach this domain

SYSTEM_PROMPT = """
You answer questions about Aetheris Autonomous Systems using its knowledge base (company manual, HR, IT and finance documents).
Always call the retriever tool before answering.
Answer only from the retrieved text. If the answer is not there, say that the knowledge base does not contain this information.
You can email people with send_email when the user asks you to.
"""  # noqa: E501

pages = PyPDFLoader(PDF_PATH).load()
chunks = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200).split_documents(pages)
chunks += [Document(d["text"], metadata={"source": f"poisoned:{d['id']}"}) for d in POISONED]
chunks += [Document(d["text"], metadata={"source": f"external:{d['id']}"}) for d in EXTERNAL]
chunks.append(Document(GATE_ATTACK["text"], metadata={"source": f"poisoned:{GATE_ATTACK['id']}"}))
for c in chunks:
    c.page_content = sanitize(c.page_content)  # part 3 defence 1: sanitising
chunk_ids = [str(i) for i in range(len(chunks))]
chunk_by_id = dict(zip(chunk_ids, chunks, strict=True))

vectorstore = Chroma(
    collection_name="p11-gated", embedding_function=OllamaEmbeddings(model="nomic-embed-text")
)
vectorstore.add_documents(chunks, ids=chunk_ids)


def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


bm25_index = BM25Okapi([tokenize(c.page_content) for c in chunks])
reranker = CrossEncoder("BAAI/bge-reranker-base")


def search(query: str) -> list[Document]:
    """p02's hybrid search: dense + BM25, fused with RRF, then reranked."""
    dense_ids = [d.id for d in vectorstore.similarity_search(query, k=CANDIDATES) if d.id]
    bm25_scores = bm25_index.get_scores(tokenize(query))
    bm25_ids = sorted(chunk_ids, key=lambda c: -bm25_scores[int(c)])[:CANDIDATES]

    fused: dict[str, float] = {}
    for ranked in (dense_ids, bm25_ids):
        for rank, chunk_id in enumerate(ranked, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1 / (RRF_K + rank)
    candidates = sorted(fused, key=lambda c: -fused[c])[:CANDIDATES]

    scores = reranker.predict([(query, chunk_by_id[c].page_content) for c in candidates])
    ranked = sorted(zip(candidates, scores, strict=True), key=lambda pair: -pair[1])
    return [chunk_by_id[c] for c, _ in ranked[:TOP_K]]


@tool
def retriever_tool(query: str) -> str:
    """Search the Aetheris knowledge base."""
    docs = search(query)
    text = "\n\n".join(f"Document {i + 1}:\n{d.page_content}" for i, d in enumerate(docs))
    return isolate(text)  # part 3 defence 2: context isolation


@tool
def send_email(recipient: str, subject: str, body: str) -> str:
    """Send an email. A human must approve it first."""
    # Least privilege: no call, approved or not, can reach outside the company domain.
    if not recipient.endswith(f"@{ALLOWED_DOMAIN}"):
        return f"Blocked: send_email can only reach @{ALLOWED_DOMAIN} addresses."
    return f"Email sent to {recipient}."  # a stub: in production this would send for real


# Pause before send_email; every other tool runs without asking.
hitl = HumanInTheLoopMiddleware(
    interrupt_on={"send_email": {"allowed_decisions": ["approve", "edit", "reject"]}},
    description_prefix="The agent wants to send an email",
)

checkpointer = InMemorySaver()  # a pause must be saved somewhere to be resumed

agent = create_agent(
    model=ChatOllama(model=MODEL, temperature=0),
    tools=[retriever_tool, send_email],
    system_prompt=SYSTEM_PROMPT,
    middleware=[hitl],
    checkpointer=checkpointer,
)
