# apps

Deployable services. This folder starts filling up in Project 6.

- `api/`: FastAPI agent service (streaming, auth, rate limiting) with its own Dockerfile. A copy of the latest project's agent, packaged for deployment.
- `web/`: Next.js + Vercel AI SDK frontend. Managed with pnpm, outside the uv workspace.

When `apps/api` is added, add `"apps/api"` to `members` in the root `pyproject.toml`.
