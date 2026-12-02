# Architecture

This is a learning repository, so it favors simplicity over reuse: each project is a self-contained copy of the previous one ("copy-forward"). See [ADR 0002](adr/0002-copy-forward-projects.md).

## Repository layout

| Folder | What lives there | Rule |
|---|---|---|
| `projects/` | One folder per roadmap project (`p00` ... `p10`) | Self-contained: a few flat scripts (`agent.py`, `ingest.py`, `eval.py`, ...) and its own `pyproject.toml` |
| `apps/` | Deployable services (`api`, `web`) | From Project 6: a copy of the latest agent, packaged to ship |
| `data/documents/` | Shared source documents (PDFs) used by several projects | Committed; load with a path relative to the script |
| `data/local/` | Large or private files | Gitignored |
| `docs/` | Architecture notes and ADRs | One ADR per significant decision |

## Copy-forward workflow

1. Copy the previous project's scripts into the new project folder, and its `dependencies` into the new `pyproject.toml` (each project README has the exact `cp` command).
2. Change only what the current project teaches.
3. Compare to see what you learned: `diff -r projects/p01-observability-baseline projects/p02-rag-hybrid`.
4. A finished project is frozen. Bug fixes go into the project you are working on now, not back into older ones.

Rules:

- Projects never import other projects. Duplicated code between projects is expected.
- Scripts in the same project import each other directly (`from ingest import build_retriever`).
- Load shared documents relative to the script, e.g. `Path(__file__).resolve().parents[2] / "data" / "documents" / "rag_sandbox_test_manual.pdf"`.

## Tooling

- **uv workspace:** one lockfile (`uv.lock`) and one `.venv` for all projects. Run a script with `make run P=<project> [F=<script>.py]`.
- **ruff** for lint and format, **pyright** for types, **pytest** for tests, all configured once in the root `pyproject.toml`. Tests are optional: put `test_*.py` files next to the scripts.
- **GitHub Actions** runs the same checks as `make check` on every PR.

The system diagram is added here as the agent takes shape (Project 4 onward).
