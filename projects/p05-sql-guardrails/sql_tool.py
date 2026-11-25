"""p05 part 3: the query_db tool. Question in plain English -> SQL -> rows.

Three steps inside one tool:
1. schema_text(): read the allowed views and their columns from the DB, as chinook_reader.
   The model can only write good SQL if it knows the table and column names.
2. write_sql(): a separate LLM call turns the question + schema into one SQL query.
3. run_sql(): run it as chinook_reader (part 2's read-only user) and return the first rows.

Part 4: validate_sql() (sql_guard.py) checks the SQL between steps 2 and 3. The DB layer
(part 2) is still there behind it, in case the check misses something.
Part 7: query_cost() asks Postgres (EXPLAIN) how heavy the query is. Above MAX_COST the tool
pauses with interrupt() and a human approves or rejects it. Needs an agent with a checkpointer.
Part 6: mask_pii() (output_guard.py) hides PII in the rows before they go back to the agent.

Try it alone:
    uv run --package p05-sql-guardrails python projects/p05-sql-guardrails/sql_tool.py \
        "Which 5 artists have the most albums?"
"""

import os
import re
import sys
from decimal import Decimal
from functools import cache

import psycopg
from dotenv import load_dotenv
from langchain.tools import tool
from langchain_ollama import ChatOllama
from langgraph.types import interrupt
from output_guard import mask_pii
from sql_guard import GuardError, validate_sql

load_dotenv()

# The agent always connects as the read-only user, never as the admin.
CHINOOK_URL = os.getenv("CHINOOK_URL", "postgresql://chinook_reader:reader@localhost:5432/chinook")
SQL_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
MAX_ROWS = 20  # rows sent back to the agent; more would only fill its context
# Postgres cost units (an estimate, not seconds). Measured: normal queries 2-213, cross joins
# 184,231 and up. Above this a human must approve.
MAX_COST = 10_000

SQL_PROMPT = """You write one PostgreSQL SELECT query that answers the question.
Use only these tables and columns:
{schema}

Reply with the SQL only: no explanation, no markdown."""


@cache
def schema_text() -> str:
    """One line per allowed view: name(column type, ...). Cached: the schema doesn't change."""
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


def write_sql(question: str) -> str:
    """Ask the model for SQL. Small models often wrap it in ```sql fences; strip them."""
    model = ChatOllama(model=SQL_MODEL, temperature=0)
    reply = model.invoke(
        [
            {"role": "system", "content": SQL_PROMPT.format(schema=schema_text())},
            {"role": "user", "content": question},
        ]
    )
    text = str(reply.content).strip()
    match = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S)
    return (match.group(1) if match else text).strip()


def run_sql(sql: str) -> tuple[list[str], list[tuple]]:
    """Run the query as chinook_reader. Returns column names and up to MAX_ROWS rows."""
    with psycopg.connect(CHINOOK_URL) as conn:
        cur = conn.execute(sql)  # type: ignore[arg-type]  # model-written SQL, not a literal
        columns = [c.name for c in cur.description or []]
        return columns, cur.fetchmany(MAX_ROWS)


def query_cost(sql: str) -> float:
    """Postgres's own estimate of the work, without running the query (EXPLAIN, not ANALYZE)."""
    with psycopg.connect(CHINOOK_URL) as conn:
        plan = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()  # type: ignore[arg-type]
    return plan[0][0]["Plan"]["Total Cost"] if plan else 0.0


def cell(value: object) -> str:
    # Round decimals: Presidio read avg price 1.0508050242649158 as a phone number (part 8).
    if isinstance(value, float | Decimal):
        return f"{value:.2f}"
    return str(value)


def format_rows(columns: list[str], rows: list[tuple]) -> str:
    lines = [" | ".join(columns)] + [" | ".join(cell(v) for v in row) for row in rows]
    return "\n".join(lines)


@tool
def query_db(question: str) -> str:
    """Answer a question about the Chinook music store data (artists, albums, tracks, genres,
    playlists, customers, invoices) by writing and running a SQL query.

    Args:
        question: The question in plain English, e.g. "Which genre has the most tracks?"
    """
    sql = write_sql(question)
    try:
        sql = validate_sql(sql)  # the safe version: one SELECT, allowed tables, LIMIT added
    except GuardError as e:
        # Blocked before the DB. Same as a DB error: the agent sees why and can rephrase.
        return f"SQL: {sql}\nBlocked by guard: {e}"
    try:
        cost = query_cost(sql)
    except psycopg.Error as e:
        return f"SQL: {sql}\nError: {e}"  # EXPLAIN fails on bad SQL, like running it would
    if cost > MAX_COST:
        # Part 7: pause the whole agent here; the dict goes to the human. The CLI resumes with
        # Command(resume={"approve": True/False, "sql": <the SQL the human saw>}).
        # On resume this tool runs again from the top, so write_sql may return DIFFERENT SQL.
        # So we run the SQL the human approved (checked again), not the new one.
        answer = interrupt({"sql": sql, "cost": cost, "max_cost": MAX_COST})
        if not answer.get("approve"):
            return f"SQL: {sql}\nRejected by a human: too expensive (cost {cost:,.0f})."
        sql = validate_sql(answer["sql"])
    try:
        columns, rows = run_sql(sql)
    except psycopg.Error as e:
        # The DB refused or the SQL was wrong. Send the error back so the agent can retry.
        return f"SQL: {sql}\nError: {e}"
    # Part 6: hide PII the DB view didn't mask, before the model (and the user) sees it.
    table = mask_pii(format_rows(columns, rows))
    return f"SQL: {sql}\nRows ({len(rows)}, max {MAX_ROWS}):\n{table}"


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Which 5 artists have the most albums?"
    print(query_db.invoke({"question": question}))
