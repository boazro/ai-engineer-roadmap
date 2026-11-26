"""Part 9: who may call /chat, and how often.

Both are FastAPI "dependencies": functions FastAPI runs before the endpoint. If one raises
HTTPException, the endpoint never runs and the caller gets that error. The agent (slow and
costly) is only reached by a caller with the right key who is under the limit.
"""

import secrets
import time
from collections import defaultdict, deque

from config import settings
from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader

# Read the key from the X-API-Key header. Using FastAPI's APIKeyHeader (instead of reading the
# header by hand) also adds an "Authorize" button to the /docs page.
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


# 401 = "Unauthorized": no key, or a wrong one.
# compare_digest takes the same time whether the first or the last character is wrong, so an
# attacker can't guess the key one character at a time by timing the answers.
def require_api_key(api_key: str | None = Security(api_key_header)) -> str:
    expected = settings.api_key.get_secret_value()
    if api_key is None or not secrets.compare_digest(api_key.encode(), expected.encode()):
        raise HTTPException(401, "missing or wrong API key")
    return api_key


# Rate limit: at most RATE_LIMIT_PER_MINUTE requests per key in any 60 s ("sliding window").
# For each key we keep the times of its recent requests and drop those older than 60 s.
# 429 = "Too Many Requests"; Retry-After tells the caller how many seconds to wait.
# Limit: this memory belongs to one server process. With several copies in the cloud each
# copy counts on its own; a shared store (Redis) or the API gateway in front fixes that.
recent_requests: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(api_key: str = Depends(require_api_key)) -> None:
    now = time.monotonic()
    times = recent_requests[api_key]
    while times and now - times[0] >= 60:
        times.popleft()
    if len(times) >= settings.rate_limit_per_minute:
        wait = int(60 - (now - times[0])) + 1
        raise HTTPException(429, "too many requests", headers={"Retry-After": str(wait)})
    times.append(now)
