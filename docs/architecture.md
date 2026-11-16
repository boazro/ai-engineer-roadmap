# Architecture

## Repository layout

| Folder | What lives there | Rule |
|---|---|---|
| `packages/` | Shared libraries (`aie-core`, `aie-rag`, `aie-evals`, ...) | Code moves here once a second project needs it |
| `projects/` | One folder per roadmap project (`p01` ... `p09`) | Learning and experiments; may depend on `packages/`, never on another project |
| `apps/` | Deployable services (`api`, `web`) | Built from `packages/`; this is the one system that ships |
| `data/documents/` | Shared source documents (PDFs) used by several projects | Committed; load with `aie_core.paths.document_path()` |
| `data/local/` | Large or private files | Gitignored |
| `docs/` | Architecture notes and ADRs | One ADR per significant decision |

## Dependency direction

```
apps/*  ──►  packages/*  ◄──  projects/*
                 │
                 ▼
             aie-core
```

- Projects never import other projects. If two projects need the same code, promote it to a package.
- Every package may depend on `aie-core`; packages avoid depending on each other otherwise.

## Tooling

- **uv workspace:** one lockfile (`uv.lock`) and one `.venv` for every member.
- **ruff** for lint and format, **pyright** for types, **pytest** for tests, all configured once in the root `pyproject.toml`.
- **GitHub Actions** runs the same checks as `make check` on every PR.

The system diagram is added here as the agent takes shape (Project 4 onward).
