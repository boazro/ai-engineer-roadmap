"""p10: the test questions both versions answer. "expect" is checked against the DB by hand:
the answer is right if it contains every expected string (case-insensitive)."""

QUESTIONS = [
    {"question": "Which artist has the most albums?", "expect": ["Iron Maiden"]},
    {"question": "Which genre has the most tracks?", "expect": ["Rock"]},
    {"question": "How many customers are there?", "expect": ["59"]},
    {"question": "Which billing country has the highest total sales?", "expect": ["USA"]},
    {"question": "What is the longest track?", "expect": ["Occupation / Precipice"]},
    {"question": "How many tracks does AC/DC have?", "expect": ["18"]},
]


def is_correct(answer: str, expect: list[str]) -> bool:
    return all(e.lower() in answer.lower() for e in expect)
