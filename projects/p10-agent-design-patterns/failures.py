"""p10 part 5: two failures, both versions: the DB is down, and an off-topic question."""

import time

import app_orchestrated
import llm_orchestrated
from langgraph.errors import GraphRecursionError

attempts = []


def broken_db(sql: str) -> str:
    attempts.append(sql)
    return "Error: connection refused (DB down)"


def run_agent(agent, question: str) -> str:
    try:
        return llm_orchestrated.ask(agent, question)["answer"]
    except GraphRecursionError:
        return "CRASH: GraphRecursionError (hit the 25-step limit)"


def run_case(name: str, question: str, agent) -> None:
    print(f"\n=== {name}: {question}")
    for version, ask in [
        ("LLM-orchestrated", lambda: run_agent(agent, question)),
        ("App-orchestrated", lambda: app_orchestrated.ask(question)["answer"]),
    ]:
        attempts.clear()
        start = time.perf_counter()
        answer = ask()
        seconds = time.perf_counter() - start
        print(f"{version}: {answer}")
        print(f"   {len(attempts)} DB attempts, {seconds:.1f} s")


if __name__ == "__main__":
    agent = llm_orchestrated.build_agent()
    app_orchestrated.ask("How many customers are there?")  # warm-up

    real_db = app_orchestrated.run_query
    app_orchestrated.run_query = llm_orchestrated.run_query = broken_db
    run_case("DB down", "How many customers are there?", agent)

    def counting_db(sql: str) -> str:
        attempts.append(sql)
        return real_db(sql)

    app_orchestrated.run_query = llm_orchestrated.run_query = counting_db
    run_case("Off-topic", "What is the weather in Paris today?", agent)
