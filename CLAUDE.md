# CLAUDE.md

## Agent file naming

- The main agent script in `projects/pNN-*` is named `rag_agent_vN.py` (p00 → `rag_agent_v0.py`, p01 → `rag_agent_v1.py`, ...).
- When copying the agent forward into a new project, rename it to match the new project's number, e.g. `cp projects/p00-course-rag-agent/rag_agent_v0.py projects/p01-observability-baseline/rag_agent_v1.py`.
