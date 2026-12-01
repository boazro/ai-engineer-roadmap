"""p08 part 7: the routing rules, as pytest. Code only: no models.

uv run pytest projects/p08-semantic-cache -q
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from router import LARGE, SMALL, route


def test_single_claims_go_to_the_small_model():
    for q in [
        "Aspirin lowers the risk of colorectal cancer.",
        "Does coffee protect against Parkinson's disease?",
        "does asprin prevent colon cancer??",  # "??" is one question, typed twice
        "hi",
    ]:
        assert route(q) == (SMALL, "default"), q


def test_two_questions_in_one_go_to_the_large_model():
    for q in [
        "Is HPV linked to cervical cancer, and does the vaccine reduce it?",
        "Does high salt intake raise blood pressure and is it linked to stroke?",
        "Is sleep linked to memory? Does it affect mood?",
    ]:
        assert route(q) == (LARGE, "multi_part"), q


def test_long_messages_go_to_the_large_model():
    story = (
        "My doctor told me that I should take statins because of my cholesterol, "
        "but my friend said statins can give you diabetes."
    )
    assert route(story) == (LARGE, "long")


def test_and_inside_one_claim_is_not_a_second_question():
    assert route("Diet and exercise improve insulin sensitivity.") == (SMALL, "default")
