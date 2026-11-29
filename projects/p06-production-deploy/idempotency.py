"""Part 10b: idempotency, so a client's retry of /chat doesn't run the question twice.

The problem: a client sends a question, the answer takes 40 s, and the client's connection drops
(or its own timeout fires) just before the answer arrives. The client can't know whether the
server finished, so it sends again. Without protection the agent runs twice: double the cost,
and the question and answer are saved in the thread twice.

The fix (same idea as Stripe's API): the client sends a unique "Idempotency-Key: <uuid>" header,
and the same key again when it retries. The server remembers the answer per key:
- new key:                       run it, save the answer under the key
- same key, answer saved:        return the saved answer, don't run again
- same key, still running:       409 Conflict ("wait and try again")
- same key, a different request: 422 (a client bug: one key must mean one request)
- the run failed:                the key is forgotten, so a retry really runs again

Kept in memory, for IDEMPOTENCY_TTL_S. Fine for our one replica; with several copies the
store must be shared (Redis, a database), or a retry could reach a copy that never saw the key.
"""

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from config import settings


@dataclass
class Entry:
    fingerprint: str  # hash of the request body, to catch one key used for two requests
    response: dict[str, Any] | None  # None = still running
    created: float


_entries: dict[str, Entry] = {}


def fingerprint(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def get(key: str) -> Entry | None:
    # Drop old entries first, so memory doesn't grow forever.
    now = time.monotonic()
    for old in [k for k, e in _entries.items() if now - e.created > settings.idempotency_ttl_s]:
        del _entries[old]
    return _entries.get(key)


def start(key: str, body_fingerprint: str) -> None:
    _entries[key] = Entry(body_fingerprint, None, time.monotonic())


def finish(key: str, response: dict[str, Any]) -> None:
    _entries[key].response = response


def forget(key: str) -> None:
    _entries.pop(key, None)
