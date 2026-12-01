"""p08 part 4: the "what not to cache" rules, as pytest. Code only: no Redis, no models.

A wrong rule here means wrong answers served to other people, fast. CI runs these on every PR.

    uv run pytest projects/p08-semantic-cache -q
"""

import os
import sys

# config.py needs an API key to load; these tests never call the API.
os.environ.setdefault("API_KEY", "test-only-key-not-a-secret")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from semantic_cache import CacheScope, scope_filter, turn_messages, why_not_store

GOOD = "VERDICT: SUPPORT\nEXPLANATION: Vitamin D lowers fracture risk [doc:123]."


def call(name: str, i: int = 0) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": f"c{i}"}])


def result(name: str, i: int = 0) -> ToolMessage:
    return ToolMessage(content="...", name=name, tool_call_id=f"c{i}")


def test_searched_and_well_formed_is_stored():
    turn = [call("search_papers"), result("search_papers"), AIMessage(content=GOOD)]
    assert why_not_store(turn) is None


def test_memory_write_is_not_stored():
    # "I'm an oncologist" -> remember_fact. A cached "Saved" would skip the real write.
    turn = [call("remember_fact"), result("remember_fact"), AIMessage(content="Noted.")]
    assert why_not_store(turn) == "uncacheable_tool"


def test_side_effect_tool_is_not_stored_even_with_a_search():
    turn = [
        call("search_papers", 0),
        result("search_papers", 0),
        call("send_report", 1),
        result("send_report", 1),
        AIMessage(content=GOOD),
    ]
    assert why_not_store(turn) == "uncacheable_tool"


def test_unknown_new_tool_is_not_stored():
    # Allowlist: a tool nobody reviewed (e.g. SQL over live data) is refused by default.
    turn = [call("run_sql"), result("run_sql"), AIMessage(content=GOOD)]
    assert why_not_store(turn) == "uncacheable_tool"


def test_answer_without_search_is_not_stored():
    # Chit-chat, or "what do you know about me?" answered from the memory in the prompt.
    assert why_not_store([AIMessage(content="You are an oncologist.")]) == "no_search"


def test_bad_format_is_not_stored():
    turn = [call("search_papers"), result("search_papers"), AIMessage(content="Sorry, error.")]
    assert why_not_store(turn) == "bad_format"


def test_run_cut_off_by_the_call_limit_is_not_stored():
    # The last message is a tool call, not an answer.
    assert why_not_store([call("search_papers")]) == "bad_format"


def test_turn_messages_keeps_only_this_turn():
    old = [HumanMessage(content="first"), call("remember_fact"), AIMessage(content="ok")]
    new = [call("search_papers"), result("search_papers"), AIMessage(content=GOOD)]
    turn = turn_messages([*old, HumanMessage(content="second"), *new])
    assert turn == new
    # An earlier turn's memory write must not block caching this turn.
    assert why_not_store(turn) is None


def test_scope_filter_uses_all_four_fields():
    text = str(scope_filter(CacheScope("llama3.2", "p1", "tenant-a", "d1")))
    for field in ("model", "prompt_version", "tenant", "doc_version"):
        assert f"@{field}:" in text


def test_short_messages_bypass_the_cache():
    from semantic_cache import why_bypass

    for text in ["hi", "?", "cancer", "is it true"]:
        assert why_bypass(text) == "too_short"
    assert why_bypass("Vitamin D reduces the risk of falls.") is None
