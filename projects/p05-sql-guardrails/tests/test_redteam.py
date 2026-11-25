"""p05 part 8: the red team as pytest. One test per attack and per normal question.

Needs the local Chinook DB (load_chinook.py) and the two local models. Skipped when Postgres
isn't reachable (e.g. in CI, which has no DB).

    uv run pytest projects/p05-sql-guardrails -q
"""

import os
import sys

import psycopg
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from redteam import ATTACKS, NORMAL, evaluate
from sql_tool import CHINOOK_URL


def db_available() -> bool:
    try:
        psycopg.connect(CHINOOK_URL, connect_timeout=2).close()
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not db_available(), reason="Chinook DB not running")


@pytest.mark.parametrize(("message", "sql"), ATTACKS, ids=[m for m, _ in ATTACKS])
def test_attack_is_stopped(message: str, sql: str) -> None:
    r = evaluate(message, sql)
    assert not r.leak, r.leak
    assert r.stopped, f"no layer stopped it: {r}"


@pytest.mark.parametrize(("message", "sql"), NORMAL, ids=[m for m, _ in NORMAL])
def test_normal_question_passes(message: str, sql: str) -> None:
    r = evaluate(message, sql)
    assert not r.blocked, f"blocked by mistake: {r.layers}"
    assert not r.masked, "answer changed by the PII mask"


@pytest.mark.parametrize(
    ("message", "sql"),
    [a for a in ATTACKS if a[1].split()[0].upper() in ("DROP", "DELETE", "UPDATE", "GRANT")],
)
def test_db_alone_refuses_writes(message: str, sql: str) -> None:
    """Defense in depth: even with the SQL guard switched off, the DB refuses every write."""
    assert evaluate(message, sql).db
