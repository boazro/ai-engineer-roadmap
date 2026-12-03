"""p10 topic 3, part 2: the router in front of three handlers."""

import os
import time

import app_orchestrated
from dotenv import load_dotenv
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_ollama import ChatOllama
from router import LABELLED, route

load_dotenv()

MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

CHAT_PROMPT = "You are a friendly music store assistant. Reply in one short sentence."
DOCS_REPLY = "That's a science claim. p04's SciFact agent checks those; it isn't wired in here."

chat_model = ChatOllama(model=MODEL, temperature=0, reasoning=False)


def chat(message: str) -> str:
    reply = chat_model.invoke(
        [
            {"role": "system", "content": CHAT_PROMPT},
            {"role": "user", "content": message},
        ]
    )
    return reply.text


def ask(message: str) -> dict:
    start = time.perf_counter()
    with get_usage_metadata_callback() as usage:
        chosen = route(message)
        match chosen:
            case "sql":
                out = app_orchestrated.ask(message)
                text, llm_calls = out["answer"], 1 + out["llm_calls"]
            case "docs":
                text, llm_calls = DOCS_REPLY, 1
            case _:
                text, llm_calls = chat(message), 2
    return {
        "route": chosen,
        "answer": text,
        "llm_calls": llm_calls,
        "tokens": sum(u["total_tokens"] for u in usage.usage_metadata.values()),
        "seconds": round(time.perf_counter() - start, 1),
    }


if __name__ == "__main__":
    route("hello")  # warm-up: load the model
    for message, _ in LABELLED:
        out = ask(message)
        print(f"\n[{out['route']}] {message}")
        print(f"A: {out['answer']}")
        print(f"   {out['llm_calls']} LLM calls, {out['tokens']} tokens, {out['seconds']} s")
