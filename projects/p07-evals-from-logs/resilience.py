"""Part 10b: retry a failed model call, with exponential backoff and jitter.

The model is another service over the network (Ollama now, a hosted API later). Network calls
sometimes fail for a moment: a dropped connection, a restart, "busy, try later" (429/503).
Failing the user's whole question for that is a waste; trying again a moment later usually works.

How long to wait between tries (LangChain's ModelRetryMiddleware does the waiting):
- Exponential backoff: 1 s, then 2 s, then 4 s (initial_delay * backoff_factor ** n), at most
  max_delay. A struggling service gets more time to recover after each failure.
- Jitter: each wait is moved randomly by up to ±25%. Without it, every client that failed at
  the same moment retries at the same moment too, and they hit the service together again
  ("thundering herd").

Only temporary errors are retried. "Model not found" or a bad request fails the same way every
time, so retrying would only make the user wait longer.

A model call is safe to retry: it only reads and returns text, it changes nothing. Tools that
change things (send_report) are never retried this way.
"""

import httpx
import structlog
from config import settings
from langchain.agents.middleware import ModelRetryMiddleware
from monitoring import MODEL_FAILURES

logger = structlog.get_logger()

# HTTP statuses that mean "not now, try later": rate limited, server error, overloaded,
# gateway problems.
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}


def is_temporary(error: Exception) -> bool:
    # Network problems: couldn't connect, connection dropped, no answer in time. (The ollama
    # client turns httpx's "can't connect" into Python's ConnectionError.)
    if isinstance(error, (httpx.TransportError, ConnectionError)):
        temporary = True
    else:
        # The ollama client (and most API clients) put the HTTP status on the error.
        temporary = getattr(error, "status_code", None) in TEMPORARY_STATUSES
    logger.warning("model call failed", error=type(error).__name__, temporary=temporary)
    MODEL_FAILURES.labels(temporary=str(temporary)).inc()  # part 13: for the alert rule
    return temporary


def model_retry() -> ModelRetryMiddleware:
    return ModelRetryMiddleware(
        max_retries=settings.model_max_retries,  # 3 = up to 4 tries in total
        retry_on=is_temporary,
        initial_delay=1.0,
        backoff_factor=2.0,
        max_delay=10.0,
        jitter=True,
        # After the last try, raise the error (-> our 500 with request_id). The default,
        # "continue", would turn the error into the agent's answer and save it in the thread.
        on_failure="error",
    )
