"""p10: the Chinook DB helpers both versions share. Slimmed from p05's sql_tool.py.

Kept: the schema text, the SQL guard (sql_guard.py, copied from p05) and running the query
as the read-only user. Left out: PII masking, injection check and cost approval; p05 covers
those, and they'd only hide the difference between the two patterns.
"""

import os
from decimal import Decimal
from functools import cache

import psycopg
from dotenv import load_dotenv
from sql_guard import GuardError, validate_sql

load_dotenv()

CHINOOK_URL = os.getenv("CHINOOK_URL", "postgresql://chinook_reader:reader@localhost:5432/chinook")
MAX_ROWS = 20


@cache
def schema_text() -> str:
    """One line per allowed view: name(column type, ...)."""
    sql = """
        SELECT table_name, string_agg(column_name || ' ' || data_type, ', '
                                      ORDER BY ordinal_position)
        FROM information_schema.columns
        WHERE table_schema = 'api'
        GROUP BY table_name ORDER BY table_name
    """
    with psycopg.connect(CHINOOK_URL) as conn:
        rows = conn.execute(sql).fetchall()
    return "\n".join(f"{table}({columns})" for table, columns in rows)


def cell(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, float | Decimal) else str(value)


def run_query(sql: str) -> str:
    """Guard, run, and format the rows. Errors come back as text, never as an exception,
    so the caller (the model or our code) can read them and try again."""
    try:
        sql = validate_sql(sql)
        with psycopg.connect(CHINOOK_URL) as conn:
            cur = conn.execute(sql)  # type: ignore[arg-type]  # model-written SQL
            columns = [c.name for c in cur.description or []]
            rows = cur.fetchmany(MAX_ROWS)
    except (GuardError, psycopg.Error) as e:
        return f"Error: {e}"
    lines = [" | ".join(columns)] + [" | ".join(cell(v) for v in row) for row in rows]
    return "\n".join(lines)
