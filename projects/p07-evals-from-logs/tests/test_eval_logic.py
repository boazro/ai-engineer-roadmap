"""p07 part 8: the code-only parts of the eval pipeline, as pytest. CI runs these on every PR.

The full gate (gate.py) needs Ollama, two models and chroma_db, which GitHub's free runners
can't run well. So the work is split:
- CI ($0, every PR): these tests. No model calls, run in seconds. They guard the code the
  gate's score depends on: if citations_ok or kappa breaks, every score after it is wrong.
- Locally before merging: `make eval-gate` (the real agent + judge, a few minutes).

    uv run pytest projects/p07-evals-from-logs -q
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agreement import cohens_kappa
from build_dataset import item_id, items_hash, load_dataset
from clean_traces import dedupe_key, redact
from judge import citations_ok, scope_ok, verdicts

# --- judge.py: the checks done by code, not by the model ---------------------------------------


def test_verdicts_reads_both_spellings():
    assert verdicts("VERDICT: NOT ENOUGH INFO\nEXPLANATION: ...") == ["NOT_ENOUGH_INFO"]
    assert verdicts("verdict: support") == ["SUPPORT"]
    assert verdicts("hello there") == []


def test_citations_must_be_retrieved():
    assert citations_ok("Yes [doc:1] and [doc:2].", ["1", "2", "3"])
    assert not citations_ok("Yes [doc:99].", ["1", "2"])  # cited a paper it never saw
    assert citations_ok("No citations at all.", [])


def test_scope_ok_without_a_side_needs_no_model():
    # No SUPPORT/CONTRADICT: passes without calling the model (so this runs in CI).
    assert scope_ok("hi", "VERDICT: NOT_ENOUGH_INFO\nEXPLANATION: not a claim.")


# --- agreement.py: Cohen's kappa ---------------------------------------------------------------


def test_kappa_known_values():
    assert cohens_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    # Always "fail" against a mixed human: 50% accuracy, but no better than chance.
    assert cohens_kappa([True, False, True, False], [False] * 4) == 0.0
    assert cohens_kappa([True, False], [False, True]) < 0  # worse than chance


# --- build_dataset.py: stable ids and the tamper check -----------------------------------------


def test_item_id_is_stable():
    assert item_id("Aspirin lowers the risk.") == item_id("Aspirin lowers the risk.")
    assert item_id("Aspirin lowers the risk.") != item_id("Aspirin raises the risk.")


def test_committed_dataset_is_untouched():
    dataset = load_dataset("v1")  # raises if someone edited datasets/v1.json by hand
    assert dataset["n_items"] == len(dataset["items"]) == 27


def test_items_hash_catches_an_edit():
    items = [{"id": "a", "question": "q"}]
    assert items_hash(items) != items_hash([{"id": "a", "question": "q edited"}])


# --- clean_traces.py: PII and duplicates -------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("mail dana@example.com now", "mail [EMAIL] now"),
        ("call 054-123-4567", "call [PHONE]"),
        ("see [doc:12345678]", "see [doc:12345678]"),  # a doc id is not a phone number
    ],
)
def test_redact(text, expected):
    assert redact(text) == expected


def test_dedupe_key_ignores_case_and_punctuation():
    assert dedupe_key("Aspirin lowers the risk.") == dedupe_key("aspirin  lowers the RISK")
