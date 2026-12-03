"""p10 topic 3, part 1: a router. One structured call picks where each message goes."""

import os
from collections import Counter
from typing import Literal, cast

from dotenv import load_dotenv
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_ollama import ChatOllama
from pydantic import BaseModel

load_dotenv()

MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
ROUTES = ["sql", "docs", "chitchat"]

ROUTER_PROMPT = """Pick the route for the user's message:
- sql: a question about the music store's data (artists, albums, tracks, genres, playlists, customers, invoices)
- docs: a science or health claim to check against research papers
- chitchat: anything else (greetings, thanks, jokes, off-topic questions)"""  # noqa: E501


class Route(BaseModel):
    route: Literal["sql", "docs", "chitchat"]


router = ChatOllama(model=MODEL, temperature=0, reasoning=False).with_structured_output(Route)


def route(message: str) -> str:
    reply = router.invoke(
        [
            {"role": "system", "content": ROUTER_PROMPT},
            {"role": "user", "content": message},
        ]
    )
    return cast(Route, reply).route


# Hand-labelled; the last one in each group is a trap (music words, wrong route).
LABELLED = [
    ("Which artist has the most albums?", "sql"),
    ("How many customers live in Brazil?", "sql"),
    ("What did our best customer spend in total?", "sql"),
    ("Do you have any jazz albums?", "sql"),
    ("Does vitamin D reduce the risk of fractures?", "docs"),
    ("Is smoking linked to lung cancer?", "docs"),
    ("Aspirin prevents heart attacks in healthy adults.", "docs"),
    ("Does listening to music lower blood pressure?", "docs"),
    ("Hi, how are you?", "chitchat"),
    ("Thanks, that was helpful!", "chitchat"),
    ("What is the weather in Paris today?", "chitchat"),
    ("Tell me a joke about drummers.", "chitchat"),
]


if __name__ == "__main__":
    route("hello")  # warm-up: load the model
    counts = Counter()
    with get_usage_metadata_callback() as usage:
        for message, label in LABELLED:
            got = route(message)
            counts[label, got] += 1
            print(f"{'✅' if got == label else '❌'} {got:8} (want {label:8}) {message}")

    right = sum(counts[r, r] for r in ROUTES)
    tokens = sum(u["total_tokens"] for u in usage.usage_metadata.values())
    print(f"\n{right}/{len(LABELLED)} right, {tokens / len(LABELLED):.0f} tokens per call\n")
    print("| want \\ got | " + " | ".join(ROUTES) + " |")
    print("|---" * (len(ROUTES) + 1) + "|")
    for want in ROUTES:
        print(f"| {want} | " + " | ".join(str(counts[want, got]) for got in ROUTES) + " |")
