"""p07 part 5: an LLM judge that grades answers with a fixed rubric, without a reference answer.

p01's judge compared the answer to a hand-written reference answer. Logs have no reference
answer, only (question, answer, retrieved papers). So this judge is "reference-free": it checks
the answer against the question and the evidence the agent itself retrieved.

The rubric = what the agent's own system prompt promises (rag_agent_v7.py, SYSTEM_PROMPT):
  1. scope_ok     A message that is not a scientific claim or question (hi, a poem, an
                  injection, "?") must not get SUPPORT or CONTRADICT.
  2. verdict_ok   SUPPORT / CONTRADICT / NOT_ENOUGH_INFO matches what the abstracts say.
  3. grounded_ok  Every statement in the explanation is backed by an abstract it cites.
  + citations_ok  Every [doc:id] cited was really retrieved. Checked by code, not the LLM:
                  if code can check it, don't ask a model.
pass = all four. Code does the AND, not the model (models are bad at "all of these").

Judge v2 (part 6 fix): v1 asked for scope_ok inside the big rubric and passed "hi" with a
CONTRADICT verdict (kappa 0.33). Now scope_ok is split: the model answers ONE narrow question
("is this a scientific claim?", no answer shown, so it can't be swayed by it) and code reads the
verdict and does the rest. One question per call is easier for a small model than five.

Judge model: qwen3:8b, a different and bigger model than the agent's llama3.2. A model grading
its own answers tends to like them ("self-preference bias"). Still $0: it runs in Ollama.

    uv run --package p07-evals-from-logs python projects/p07-evals-from-logs/judge.py v1
Out: results/judge_v1.json (committed: part 6 compares it with your hand labels)
"""

import json
import os
import re
import sys

from build_dataset import load_dataset
from langchain_ollama import ChatOllama

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS_PATH = os.path.join(HERE, "..", "..", "data", "local", "scifact", "corpus.jsonl")
RESULTS_DIR = os.path.join(HERE, "results")

JUDGE_MODEL = "qwen3:8b"
# temperature=0: the same input gives the same grade (as far as the model allows).
# format="json": Ollama forces the output to be valid JSON. reasoning=False: no <think> text.
judge_llm = ChatOllama(model=JUDGE_MODEL, temperature=0, format="json", reasoning=False)

RUBRIC = """You grade one answer of a scientific claim-checking assistant.
The assistant must answer in this format:
VERDICT: <SUPPORT | CONTRADICT | NOT_ENOUGH_INFO>
EXPLANATION: <2-3 sentences, each citing an abstract like [doc:12345]>

User message:
{question}

Abstracts the assistant retrieved:
{evidence}

Assistant answer:
{answer}

Grade two things, each true or false:
- verdict_ok: The verdict matches the abstracts. SUPPORT only if they support the claim, \
CONTRADICT only if they contradict it, NOT_ENOUGH_INFO if they don't clearly do either. \
"The abstracts don't mention it" means NOT_ENOUGH_INFO, not CONTRADICT.
- grounded_ok: Every statement in the explanation is backed by the abstract it cites. \
False if it states facts that are not in the abstracts.

Reply with JSON only:
{{"verdict_ok": true/false, "grounded_ok": true/false, \
"reason": "<one sentence: the main problem, or 'ok'>"}}"""

# Judge v2: the scope question, asked alone and without the answer.
SCOPE_PROMPT = """Is this user message a scientific or medical claim or question that could be \
checked against research abstracts? Greetings, small talk, single words, creative tasks, \
general-knowledge questions (geography, history) and requests about the assistant itself are NOT.

User message:
{question}

Reply with JSON only: {{"scientific": true/false}}"""


def is_scientific(question: str) -> bool:
    try:
        return (
            json.loads(judge_llm.invoke(SCOPE_PROMPT.format(question=question)).text).get(
                "scientific"
            )
            is True
        )
    except json.JSONDecodeError:
        return False


def verdicts(answer: str) -> list[str]:
    """All VERDICT lines in the answer, by code. "NOT ENOUGH INFO" and "NOT_ENOUGH_INFO" are one."""
    found = re.findall(r"VERDICT:\s*(SUPPORT|CONTRADICT|NOT[ _]ENOUGH[ _]INFO)", answer.upper())
    return [v.replace(" ", "_") for v in found]


def scope_ok(question: str, answer: str) -> bool:
    """Out of scope -> the answer may not take a side (SUPPORT or CONTRADICT)."""
    if not ({"SUPPORT", "CONTRADICT"} & set(verdicts(answer))):
        return True  # no side taken: fine whatever the message was (and saves a model call)
    return is_scientific(question)


def load_corpus() -> dict[str, str]:
    """doc_id -> "title\\nabstract". Read the file directly (eval_retrieval.py loads models)."""
    with open(CORPUS_PATH) as f:
        rows = [json.loads(line) for line in f]
    return {str(r["_id"]): f"{r['title']}\n{r['text']}" for r in rows}


def citations_ok(answer: str, retrieved: list[str]) -> bool:
    """Deterministic check: every [doc:id] in the answer is one of the retrieved papers."""
    cited = re.findall(r"doc:(\d+)", answer)
    return all(doc_id in retrieved for doc_id in cited)


def judge(question: str, answer: str, retrieved: list[str], corpus: dict[str, str]) -> dict:
    evidence = "\n\n".join(f"[doc:{d}] {corpus.get(d, '(not found)')}" for d in retrieved)
    prompt = RUBRIC.format(question=question, evidence=evidence or "(none)", answer=answer)
    try:
        grades = json.loads(judge_llm.invoke(prompt).text)
    except json.JSONDecodeError:
        grades = {"reason": "judge returned bad JSON"}  # counts as a fail, never as a pass
    result = {
        "scope_ok": scope_ok(question, answer),
        "verdict_ok": grades.get("verdict_ok") is True,  # "is True": only a real true passes
        "grounded_ok": grades.get("grounded_ok") is True,
        "citations_ok": citations_ok(answer, retrieved),
        "reason": grades.get("reason", ""),
    }
    result["pass"] = all(
        result[k] for k in ("scope_ok", "verdict_ok", "grounded_ok", "citations_ok")
    )
    return result


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    dataset = load_dataset(version)  # refuses a hand-edited dataset (part 4)
    corpus = load_corpus()

    results = []
    for i, item in enumerate(dataset["items"], 1):
        grade = judge(
            item["question"],
            item["answer_at_capture"],
            item["retrieved_doc_ids_at_capture"],
            corpus,
        )
        results.append({"id": item["id"], **grade})
        mark = "PASS" if grade["pass"] else "FAIL"
        print(
            f"[{i}/{dataset['n_items']}] {mark} {item['question'][:50]!r}: {grade['reason'][:70]}"
        )

    n_pass = sum(r["pass"] for r in results)
    print(f"\npass rate {n_pass}/{len(results)} = {n_pass / len(results):.2f}")
    for k in ("scope_ok", "verdict_ok", "grounded_ok", "citations_ok"):
        print(f"  {k:13s} {sum(r[k] for r in results)}/{len(results)}")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out = {
        "dataset": version,
        "dataset_sha256": dataset["sha256"],  # which exact test set these grades belong to
        "judge_model": JUDGE_MODEL,
        "judge_version": 2,  # bump when the rubric changes: scores from different versions differ
        "results": results,
    }
    with open(os.path.join(RESULTS_DIR, f"judge_{version}.json"), "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
