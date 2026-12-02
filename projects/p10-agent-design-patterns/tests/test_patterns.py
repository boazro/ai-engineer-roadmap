"""p10 part 5: both versions tested with a fake model; no Ollama or DB needed."""

import os
import sys

from langchain.agents import create_agent
from langchain_core.language_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app_orchestrated
import llm_orchestrated
from structured import SqlQuery

ROWS = "count\n59"
ERROR = "Error: relation customers does not exist"


def fake_app(monkeypatch, db_results: list[str]) -> list[str]:
    """Replace the model and the DB. Returns the feedback each write_sql call got."""
    feedbacks = []

    def write_sql(question, feedback=""):
        feedbacks.append(feedback)
        return SqlQuery(sql="SELECT COUNT(*) FROM customer", tables=["customer"])

    results = iter(db_results)
    monkeypatch.setattr(app_orchestrated, "write_sql", write_sql)
    monkeypatch.setattr(app_orchestrated, "run_query", lambda sql: next(results))
    monkeypatch.setattr(app_orchestrated, "answer", lambda q, rows: "There are 59 customers.")
    return feedbacks


def test_app_happy_path(monkeypatch):
    fake_app(monkeypatch, [ROWS])
    out = app_orchestrated.ask("How many customers?")
    assert out["answer"] == "There are 59 customers."
    assert out["llm_calls"] == 2


def test_app_retries_with_the_error(monkeypatch):
    feedbacks = fake_app(monkeypatch, [ERROR, ROWS])
    out = app_orchestrated.ask("How many customers?")
    assert out["llm_calls"] == 3
    assert ERROR in feedbacks[1]


def test_app_gives_up_after_max_tries(monkeypatch):
    fake_app(monkeypatch, [ERROR, ERROR])
    out = app_orchestrated.ask("How many customers?")
    assert out["answer"] == "Sorry, I couldn't answer that."
    assert out["llm_calls"] == 2  # two SQL tries, no answer call


class FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def test_agent_runs_the_scripted_tool_call(monkeypatch):
    # We must script every model turn, tool call ids included.
    script = [
        AIMessage("", tool_calls=[{"name": "run_sql", "args": {"sql": "SELECT 1"}, "id": "1"}]),
        AIMessage("There are 59 customers."),
    ]
    ran = []
    monkeypatch.setattr(llm_orchestrated, "run_query", lambda sql: ran.append(sql) or ROWS)
    agent = create_agent(
        model=FakeToolModel(messages=iter(script)),
        tools=[llm_orchestrated.get_schema, llm_orchestrated.run_sql],
    )
    result = agent.invoke({"messages": [{"role": "user", "content": "How many customers?"}]})
    assert ran == ["SELECT 1"]
    assert result["messages"][-1].content == "There are 59 customers."
