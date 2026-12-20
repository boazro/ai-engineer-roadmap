# CLAUDE.md

## Workflow kit

Shared workflow (review agents, ways of working, guards) comes from the `workflow-kit` plugin, kept in its own repo: https://github.com/boazro/ai-software-engineer-workflow-kit. Its guards read the limits in `.claude/guards.json` here.

## Starting a new project (pNN)

Whenever the conversation starts a new project/chapter, open with these steps, in order:

1. Check that the current branch is up to date with `main` (fetch, then compare).
2. A short explanation of what this project teaches.
3. What problem this project solves.
4. What we reuse from earlier projects, and how.
5. Offer to create a new branch from `main` for this project's changes.

## Agent file naming

A project that doesn't change the main agent (e.g. p05, which teaches one guarded tool) may skip copying it and use a small agent focused on that project instead (`sql_agent.py` in p05). The next project that needs the full agent copies it from the last project that has it.

- The main agent script in `projects/pNN-*` is named `rag_agent_vN.py` (p00 → `rag_agent_v0.py`, p01 → `rag_agent_v1.py`, ...).
- When copying the agent forward into a new project, rename it to match the new project's number, e.g. `cp projects/p00-course-rag-agent/rag_agent_v0.py projects/p01-observability-baseline/rag_agent_v1.py`.

## Client-side tests (`apps/web`)

- Use Jest.
- Each topic starts with `describe`.
- Each test uses `it`, and its description always starts with "should ...".
- Each test checks business behavior. The description says which business rule it covers, in business words only, with no technical terms.
