# Project 0: Course RAG agent (the "before" snapshot)

The final exercise of the LangGraph course: a RAG agent over one PDF, using Ollama for the LLM and embeddings and Chroma as the vector store.

It is kept **as written**, so later projects have a visible starting point to measure against. The only change is that `pdf_path` now points to the shared [`data/documents/`](../../data/documents) folder. Lint, type checks, and pre-commit hooks skip `RAG_Agent.py` on purpose.

## Run

```bash
ollama pull llama3.2 && ollama pull nomic-embed-text
# put Stock_Market_Performance_2024.pdf in data/documents/
uv run --package p00-course-rag-agent python projects/p00-course-rag-agent/RAG_Agent.py
```

## Known issues (fixed in later projects)

| Issue | Fixed in |
|---|---|
| Ingestion is not idempotent: `Chroma.from_documents` re-adds the same chunks on every run, so results fill with duplicates | p01 |
| No measurement: no way to tell whether a change helped | p01 |
| Citations are only requested in the prompt; there are no page numbers and nothing verifies them | p02 |
| `from operator import add as add_messages` is plain list concatenation, not LangGraph's `add_messages` reducer | p04 |
| No memory between questions: every `invoke` starts with a fresh message list | p04 |
