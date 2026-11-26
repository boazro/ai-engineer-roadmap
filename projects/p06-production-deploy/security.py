"""Part 9: who may call /chat, and how often.

- require_api_key: a FastAPI "dependency", a function FastAPI runs before the endpoint. If it
  raises HTTPException, the endpoint never runs and the caller gets that error.
- limiter: slowapi, a rate-limit library for FastAPI. server.py puts @limiter.limit(...) on
  each endpoint it protects.
The agent (slow and costly) is only reached by a caller with the right key who is under the limit.
"""

import hashlib
import secrets
from typing import Annotated

from config import settings
from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from slowapi import Limiter

# The standard header for credentials: "Authorization: Bearer <key>". FastAPI's HTTPBearer
# reads it (and returns None if it's missing or isn't "Bearer ..."). It also adds an
# "Authorize" button to the /docs page.
bearer = HTTPBearer(auto_error=False)


# 401 = "Unauthorized": no key, or a wrong one. WWW-Authenticate tells the caller which kind
# of credentials we expect (the HTTP standard asks for it on a 401).
# compare_digest takes the same time whether the first or the last character is wrong, so an
# attacker can't guess the key one character at a time by timing the answers.
def require_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> None:
    expected = settings.api_key.get_secret_value()
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(), expected.encode()
    ):
        raise HTTPException(401, "missing or wrong API key", headers={"WWW-Authenticate": "Bearer"})


# Rate limit: who is "one caller"? We count per API key. The limiter keeps its counters under
# this name, so we use a hash of the key, never the key itself: with a shared store (Redis)
# the counter names are visible to anyone who can read it.
def caller_id(request: Request) -> str:
    return hashlib.sha256(request.headers.get("Authorization", "").encode()).hexdigest()[:16]


# - moving-window: at most N requests in ANY 60 s (a "fixed window" resets at :00 of each
#   minute, so a caller could send 2N around the reset).
# - headers_enabled: add X-RateLimit-Limit / -Remaining / -Reset to answers, and Retry-After
#   to a 429 ("Too Many Requests"), so a caller knows when to try again.
# - Counters live in memory, so each server copy counts on its own. With several copies in the
#   cloud, one line changes that: storage_uri="redis://..." (all copies share one counter).
limiter = Limiter(key_func=caller_id, strategy="moving-window", headers_enabled=True)
RATE_LIMIT = f"{settings.rate_limit_per_minute}/minute"
