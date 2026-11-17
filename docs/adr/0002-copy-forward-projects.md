# ADR 0002: Copy-forward projects instead of shared packages

- **Status:** Accepted (supersedes the `packages/` part of [ADR 0001](0001-uv-workspace-monorepo.md))
- **Date:** 2026-11-17

## Context

ADR 0001 split shared code into `packages/*` (`aie-core`, `aie-rag`, `aie-evals`, ...) and had projects depend on them. In practice this adds work that does not help learning: deciding when code is "shared", moving it between folders, and managing imports between workspace members. The repository is a learning project, not a product.

## Decision

- Remove `packages/`. Each project in `projects/` is self-contained.
- A new project starts as a copy of the previous project's scripts and dependencies, then changes only what that project teaches.
- Projects are flat scripts (`agent.py`, `ingest.py`, `eval.py`, ...) with `package = false`, not `src/` packages.
- Keep the uv workspace from ADR 0001: one lockfile, one `.venv`, shared ruff/pyright/pytest config.

## Alternatives considered

- **Keep shared packages:** less duplication, but every project needs decisions about where code lives.
- **One evolving agent with a git tag per project:** no duplication, but earlier versions are not visible side by side and cannot be run without checking out old tags.

## Consequences

- Code is duplicated between projects. A fix in one project does not reach the others; finished projects are frozen.
- `diff -r` between two project folders shows exactly what each project changed.
- From Project 6, `apps/api` is a copy of the latest agent, packaged for deployment.
