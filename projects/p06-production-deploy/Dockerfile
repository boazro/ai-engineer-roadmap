# The agent API as a container image. Build from the repo root (see README "Docker").

# --- Stage 1: build -----------------------------------------------------------------------------
# Installs the Python packages into /app/.venv. It has uv and the build tools; none of that is
# needed to run the app, so it stays behind in this stage.
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
# Use the image's Python (don't download another); copy files into the venv instead of linking.
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app

# Only the files that list the packages. Docker caches this layer, so editing a .py file
# doesn't reinstall every package on the next build.
COPY pyproject.toml uv.lock ./
COPY projects/p06-production-deploy/pyproject.toml projects/p06-production-deploy/
# --frozen: install exactly what uv.lock says. --no-dev: no pytest/ruff in production.
RUN uv sync --frozen --no-dev --package p06-production-deploy

# --- Stage 2: run -------------------------------------------------------------------------------
# A fresh slim image with only the venv and our code.
FROM python:3.12-slim
# Run as a normal user, not root: if someone breaks into the app, they can't change the system.
RUN useradd --create-home app
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
# Same folder layout as the repo, so the paths in the code (../../data/...) still work.
# --chown: the app writes checkpoints.sqlite here, so the folder must belong to it.
COPY --chown=app:app projects/p06-production-deploy/*.py projects/p06-production-deploy/
ENV PATH="/app/.venv/bin:$PATH"
USER app
# The model cache folder must exist and belong to app. Otherwise Docker creates the
# compose volume for it as root, and the reranker download fails with PermissionError.
RUN mkdir -p /home/app/.cache/huggingface

EXPOSE 8000

# Part 7: Docker calls /health every 30 s and marks the container "unhealthy" after 3 failures
# in a row. start-period: startup takes ~10-60 s (reranker download), so failures don't count yet.
# The slim image has no curl, so the check is a one-line Python request.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"]

# --host 0.0.0.0: listen on all network interfaces. The default (127.0.0.1) would only accept
# connections from inside the container itself.
# The JSON ("exec") form matters for shutdown: uvicorn is the main process and gets Docker's
# SIGTERM itself. (The plain-text form runs it under /bin/sh, which doesn't pass SIGTERM on,
# so Docker waits and then kills it mid-request.)
# --timeout-graceful-shutdown 50: after SIGTERM, wait up to 50 s for open requests to finish.
# It must be shorter than the platform's wait before SIGKILL (compose: stop_grace_period).
CMD ["uvicorn", "server:app", "--app-dir", "projects/p06-production-deploy", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "50"]
