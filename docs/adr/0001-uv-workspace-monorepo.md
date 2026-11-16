# ADR 0001: uv workspace monorepo

- **Status:** Accepted
- **Date:** 2026-11-16

## Context

The roadmap has nine projects that build on each other and share code (retrievers, eval metrics, LLM clients). Each project should be separately runnable and documented, while shared code stays in one place.

## Decision

Use a single repository managed as a **uv workspace**:

- `packages/*` for shared libraries, `projects/*` for the nine learning projects, `apps/*` for deployable services.
- Each member has its own `pyproject.toml` and `src/` layout; members depend on each other with `{ workspace = true }` sources.
- One lockfile and shared tool configuration (ruff, pyright, pytest) at the root.

## Alternatives considered

- **One repo per project:** duplicates shared code and tooling; cross-project changes need several PRs.
- **Single package with subfolders:** no per-project dependencies, so heavy libraries (torch, unsloth) would be installed for every project.
- **Pants / Bazel / Nx:** strong for large orgs, too much setup for nine projects.

## Consequences

- `uv sync --all-packages` installs everything; `uv run --package <name>` runs one member.
- All members share one resolved dependency set, so version conflicts surface early. If a project needs a conflicting heavy dependency (e.g. fine-tuning in Project 9), it can be excluded from the workspace and given its own environment.
