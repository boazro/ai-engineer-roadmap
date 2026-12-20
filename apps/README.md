# apps

Deployable services. This folder starts filling up in Project 6.

- `api/`: FastAPI agent service (streaming, auth, rate limiting) with its own Dockerfile. A copy of the latest project's agent, packaged for deployment.
- `web/`: Next.js chat frontend (plain `fetch` for SSE, no AI SDK). Managed with npm, outside the uv workspace. See `web/README.md`.

When `apps/api` is added, add `"apps/api"` to `members` in the root `pyproject.toml`.
