# data

Shared data for every project in the monorepo.

| Folder | Committed | What goes there |
|---|---|---|
| [`documents/`](documents) | Yes | Source documents (PDFs etc.) that projects ingest and query |
| `local/` | No (gitignored) | Large or private files: model weights, big datasets, anything you can't share |

Load documents through the shared helper instead of hard-coding paths, so the code works from any project and from any working directory:

```python
from aie_core.paths import document_path

pdf = document_path("Stock_Market_Performance_2024.pdf")
```

Small, project-specific fixtures (golden sets, eval datasets) stay inside the project that owns them, e.g. `projects/p01-observability-baseline/evals/golden.jsonl`.
