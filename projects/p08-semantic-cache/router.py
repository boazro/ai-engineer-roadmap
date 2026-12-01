"""p08 part 7: model routing. Send each question to the cheapest model that can handle it.

The cache (parts 2-6) saves money only on repeats. Routing saves on every request: most
questions are simple, and a small model costs a fraction of a large one (Claude Haiku 5.5 is
20x cheaper than Sonnet 5.5 per token). Locally: llama3.2 (3B, small) vs qwen3:8b (large).

The router itself must be much cheaper than what it saves, so this one is plain rules: no
model call, ~0 ms, and every decision can be explained. Other kinds of routers, for later:
- a small LLM classifier ("is this simple or complex?"): smarter, but one more call per request.
- an embedding classifier trained on graded examples: cheap at run time, needs labeled data.
- cascade: try the small model first, escalate when its answer fails a check. Pays twice on
  the hard ones.

Rules (large = worth the bigger model):
- multi_part: more than one question in one message ("does X..., and is it linked to Y?").
  The agent has to search for each part and combine them.
- long: LONG_WORDS or more words. Usually a story with the claim buried inside ("my doctor
  told me..."), which a small model often misreads.
Everything else goes to the small model, including chit-chat ("hi"): it should be refused,
and refusing doesn't need a big model.
"""

import re

SMALL, LARGE = "small", "large"
LONG_WORDS = 15
# A second question joined to the first: "..., and does ...", "... and is it ...".
SECOND_QUESTION = re.compile(r"\b(and|or)\s+(is|are|does|do|did|can|could|will|would|should)\b")


def route(question: str) -> tuple[str, str]:
    """(SMALL or LARGE, the rule that decided). The reason is also a metric/log label."""
    # Runs of "?" count once: "??" is one question typed with feeling, not two.
    if len(re.findall(r"\?+", question)) > 1 or SECOND_QUESTION.search(question.lower()):
        return LARGE, "multi_part"
    if len(question.split()) >= LONG_WORDS:
        return LARGE, "long"
    return SMALL, "default"
