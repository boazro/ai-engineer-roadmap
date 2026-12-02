"""p10 part 2: structured output. The model must return a SqlQuery object, not free text."""

import os

from db import run_query, schema_text
from dotenv import load_dotenv
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field
from questions import QUESTIONS, is_correct
from sql_guard import ALLOWED_TABLES

load_dotenv()

MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

SQL_PROMPT = """Write one PostgreSQL SELECT query that answers the question.
Use only these tables and columns:
{schema}"""


class SqlQuery(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT query, no markdown")
    tables: list[str] = Field(description="The tables the query reads")


def write_sql(question: str, feedback: str = "") -> SqlQuery:
    """feedback: the last failed SQL and its error, so the model can fix it."""
    model = ChatOllama(model=MODEL, temperature=0, reasoning=False)
    writer = model.with_structured_output(SqlQuery)
    return writer.invoke(
        [
            {"role": "system", "content": SQL_PROMPT.format(schema=schema_text())},
            {"role": "user", "content": f"{question}\n\n{feedback}".strip()},
        ]
    )


if __name__ == "__main__":
    right = 0
    for q in QUESTIONS:
        query = write_sql(q["question"])
        rows = run_query(query.sql)
        ok = is_correct(rows, q["expect"])
        right += ok
        unknown = set(query.tables) - ALLOWED_TABLES
        print(f"\nQ: {q['question']}")
        print(f"  {type(query).__name__}(tables={query.tables})")
        print(f"  {' '.join(query.sql.split())}")
        print(f"  rows: {rows.splitlines()[1:2]}  {'✅' if ok else '❌'}")
        if unknown:
            print(f"  ⚠️ tables not in the DB: {unknown}")
    print(f"\n{right}/{len(QUESTIONS)} right")
