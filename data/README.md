# data

Shared data for every project in the monorepo.

| Folder | Committed | What goes there |
|---|---|---|
| [`documents/`](documents) | Yes | Source documents (PDFs etc.) that projects ingest and query |
| `local/` | No (gitignored) | Large or private files: model weights, big datasets, anything you can't share |

Load documents with a path relative to the script, so it works from any working directory (`projects/<project>/<script>.py` is two levels below the repo root):

```python
from pathlib import Path

DOCUMENTS_DIR = Path(__file__).resolve().parents[2] / "data" / "documents"
pdf = DOCUMENTS_DIR / "rag_sandbox_test_manual.pdf"
```

Small, project-specific fixtures (golden sets, eval datasets) stay inside the project that owns them, e.g. `projects/p01-observability-baseline/evals/golden.jsonl`.
