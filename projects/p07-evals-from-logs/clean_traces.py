"""p07 part 3: clean the exported traces before they become test cases.

Raw logs are messy. Before a trace may go into a test set (which is shared, committed to git
and kept for a long time), we:
1. parse it:  pull the question, the answer and the papers the agent retrieved out of the
              raw message list
2. drop:      failed calls and empty questions (nothing to test)
3. redact:    personal data (emails, phone numbers), so a test set never leaks user data
4. dedupe:    the same question asked twice counts once (otherwise it weighs double in scores)

    uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/clean_traces.py
In:  data/local/p07/raw_traces.jsonl   (from export_traces.py)
Out: data/local/p07/clean_traces.jsonl
"""

import contextlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "..", "data", "local", "p07")
IN_PATH = os.path.join(DATA_DIR, "raw_traces.jsonl")
OUT_PATH = os.path.join(DATA_DIR, "clean_traces.jsonl")

# --- 1. Parse ---------------------------------------------------------------------------------


def parse(raw: dict) -> dict:
    """Turn one raw trace into {question, answer, retrieved_doc_ids, ...}.

    raw["output"] is the agent's final state as a JSON string: the whole conversation, e.g.
    human (question) -> ai (tool call) -> tool (search results) -> ai (final answer).
    """
    messages = json.loads(raw["output"])["messages"] if raw["output"] else []
    question = next((m["content"] for m in messages if m["type"] == "human"), "")
    ai_messages = [m for m in messages if m["type"] == "ai"]
    answer = ai_messages[-1]["content"] if ai_messages else ""

    # Which papers did search_papers return? Their doc_ids are the evidence the answer used.
    doc_ids = []
    for m in messages:
        if m["type"] == "tool" and m.get("name") == "search_papers":
            # a tool error message instead of results: no doc_ids
            with contextlib.suppress(json.JSONDecodeError, KeyError, TypeError):
                doc_ids += [str(p["doc_id"]) for p in json.loads(m["content"])["papers"]]

    return {
        "trace_id": raw["trace_id"],
        "timestamp": raw["timestamp"],
        "tags": raw["tags"],
        "question": question.strip(),
        "answer": answer.strip(),
        "retrieved_doc_ids": doc_ids,
        "latency_s": raw["latency_s"],
        "level": raw["level"],
    }


# --- 2. Drop ----------------------------------------------------------------------------------


def drop_reason(row: dict) -> str | None:
    """Why this row can't be a test case, or None if it can."""
    if row["level"] == "ERROR":
        return "error"
    if not row["question"]:
        return "empty question"
    if not row["answer"]:
        return "empty answer"
    return None


# --- 3. Redact --------------------------------------------------------------------------------

# Simple patterns, good enough to learn the idea. Real systems use a PII library
# (e.g. Microsoft Presidio) that also finds names, addresses and ID numbers.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
# 8+ digits, maybe with spaces, dashes, (). (?<![\w:]) = not right after a letter, digit or ":",
# so citations like [doc:12345678] are not taken for phone numbers (a false positive we hit).
PHONE = re.compile(r"(?<![\w:])\+?\d[\d\s().-]{7,}\d")


def redact(text: str) -> str:
    text = EMAIL.sub("[EMAIL]", text)
    return PHONE.sub("[PHONE]", text)


# --- 4. Dedupe --------------------------------------------------------------------------------


def dedupe_key(question: str) -> str:
    """Same question = same text after lower case, no punctuation, single spaces.

    So "Aspirin lowers the risk." and "aspirin lowers the risk" are one question.
    """
    text = re.sub(r"[^\w\s]", "", question.lower())
    return " ".join(text.split())


# --- Run --------------------------------------------------------------------------------------


def main():
    with open(IN_PATH) as f:
        raw_rows = [json.loads(line) for line in f]

    dropped: dict[str, int] = {}
    seen: set[str] = set()
    clean = []
    for raw in raw_rows:
        row = parse(raw)
        reason = drop_reason(row)
        if reason is None and dedupe_key(row["question"]) in seen:
            reason = "duplicate"
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
            continue
        seen.add(dedupe_key(row["question"]))
        row["question"] = redact(row["question"])
        row["answer"] = redact(row["answer"])
        clean.append(row)

    with open(OUT_PATH, "w") as f:
        for row in clean:
            f.write(json.dumps(row) + "\n")
    print(f"{len(raw_rows)} raw -> {len(clean)} clean. Dropped: {dropped or 'none'}")
    print(f"wrote {os.path.relpath(OUT_PATH)}")


if __name__ == "__main__":
    main()
