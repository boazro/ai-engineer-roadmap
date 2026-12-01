"""p07 part 2: export the agent's production traces from Langfuse to a JSONL file.

These logs are the raw material for the test set: real questions real users asked,
not questions we made up (like p01's hand-written golden set).

One agent call = one trace (named "chat" by run_config in
rag_agent_v8.py). Its root observation holds the user's question (input) and the answer (output).

Run (Langfuse must be up: `make langfuse-up`, keys in .env):
    uv run --package p08-semantic-cache python projects/p08-semantic-cache/export_traces.py
Output: data/local/p07/raw_traces.jsonl (git-ignored: real user questions may hold private data).
"""

import json
import os
from datetime import UTC, datetime, timedelta

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))  # Langfuse keys + base URL (before importing langfuse)

from langfuse import get_client  # noqa: E402

OUT_PATH = os.path.join(HERE, "..", "..", "data", "local", "p07", "raw_traces.jsonl")
DAYS_BACK = 30  # how far back to read logs
# The trace tags rag_agent_v6/v7/v8 set: the API (real users) and the CLI (us, testing).
KEEP_TAGS = {"p06-api", "p07-api", "p08-api", "p06-cli", "p07-cli", "p08-cli"}


def fetch_root_observations(since: datetime) -> list:
    """Page through all root observations since a date (Langfuse returns max 1000 per page)."""
    langfuse = get_client()
    results, cursor = [], None
    while True:
        page = langfuse.api.observations.get_many(
            # Not name="chat": the root observation is named "LangGraph"; "chat" is the
            # *trace* name (trace_name). We filter on that in main().
            is_root_observation=True,
            from_start_time=since,
            # Field groups to return: io = input/output, metrics = latency, trace_context = tags.
            fields="core,basic,io,metrics,trace_context",
            limit=100,
            cursor=cursor,
        )
        results.extend(page.data)
        cursor = page.meta.cursor
        if not cursor:  # no next page
            return results


def to_record(obs) -> dict:
    """Keep only the fields the next parts need, as plain JSON."""
    return {
        "trace_id": obs.trace_id,
        "timestamp": obs.start_time.isoformat(),
        "session_id": obs.session_id,
        "tags": obs.tags or [],
        "input": obs.input,  # a raw string: the agent's input (holds the user's question)
        "output": obs.output,  # a raw string: the agent's final state (holds the answer)
        "latency_s": obs.latency,
        "level": obs.level,  # "ERROR" if the call failed
    }


def main():
    since = datetime.now(UTC) - timedelta(days=DAYS_BACK)
    observations = fetch_root_observations(since)
    records = [
        to_record(o)
        for o in observations
        if o.trace_name == "chat" and KEEP_TAGS & set(o.tags or [])
    ]

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")  # JSONL: one JSON object per line
    print(
        f"{len(observations)} root traces since {since:%Y-%m-%d}, kept {len(records)} with our tags"
    )
    print(f"wrote {os.path.relpath(OUT_PATH)}")


if __name__ == "__main__":
    main()
