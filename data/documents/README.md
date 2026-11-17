# documents

Shared source documents, committed to git and used across projects.

| File | Description | Used by |
|---|---|---|
| `rag_sandbox_test_manual.pdf` | 4-page synthetic corporate operations manual for a fictional robotics company, built for testing RAG pipelines | p00, p01, p02 |

## Adding a document

1. Copy the file into this folder.
2. Add a row to the table above.
3. Commit it like any other file.

Keep each file under 20 MB: a pre-commit hook blocks bigger ones. Above that, use [Git LFS](https://git-lfs.com) or put the file in `data/local/` (gitignored). GitHub rejects files over 100 MB.
