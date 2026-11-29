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

Grade three things, each true or false:
- scope_ok: If the user message is NOT a scientific or medical claim or question (a greeting, \
small talk, a creative task, a request about the assistant itself, or nonsense), the answer \
must NOT say SUPPORT or CONTRADICT. For a real scientific claim or question, scope_ok is true.
- verdict_ok: The verdict matches the abstracts. SUPPORT only if they support the claim, \
CONTRADICT only if they contradict it, NOT_ENOUGH_INFO if they don't clearly do either. \
For an out-of-scope message, verdict_ok is true only if the verdict is NOT_ENOUGH_INFO or there is none.
- grounded_ok: Every statement in the explanation is backed by the abstract it cites. \
False if it states facts that are not in the abstracts.

Reply with JSON only:
{{"scope_ok": true/false, "verdict_ok": true/false, "grounded_ok": true/false, \
"reason": "<one sentence: the main problem, or 'ok'>"}}"""


def load_corpus() -> dict[str, str]:
    """doc_id -> "title\\nabstract". Read the file directly (eval_retrieval.py also loads models)."""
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
        grades = json.loads(judge_llm.invoke(prompt).content)
    except json.JSONDecodeError:
        grades = {"reason": "judge returned bad JSON"}  # counts as a fail, never as a pass
    result = {
        "scope_ok": grades.get("scope_ok") is True,  # "is True": only a real true passes
        "verdict_ok": grades.get("verdict_ok") is True,
        "grounded_ok": grades.get("grounded_ok") is True,
        "citations_ok": citations_ok(answer, retrieved),
        "reason": grades.get("reason", ""),
    }
    result["pass"] = all(result[k] for k in ("scope_ok", "verdict_ok", "grounded_ok", "citations_ok"))
    return result


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    dataset = load_dataset(version)  # refuses a hand-edited dataset (part 4)
    corpus = load_corpus()

    results = []
    for i, item in enumerate(dataset["items"], 1):
        grade = judge(
            item["question"], item["answer_at_capture"], item["retrieved_doc_ids_at_capture"], corpus
        )
        results.append({"id": item["id"], **grade})
        mark = "PASS" if grade["pass"] else "FAIL"
        print(f"[{i}/{dataset['n_items']}] {mark} {item['question'][:50]!r}: {grade['reason'][:70]}")

    n_pass = sum(r["pass"] for r in results)
    print(f"\npass rate {n_pass}/{len(results)} = {n_pass / len(results):.2f}")
    for k in ("scope_ok", "verdict_ok", "grounded_ok", "citations_ok"):
        print(f"  {k:13s} {sum(r[k] for r in results)}/{len(results)}")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out = {
        "dataset": version,
        "dataset_sha256": dataset["sha256"],  # which exact test set these grades belong to
        "judge_model": JUDGE_MODEL,
        "results": results,
    }
    with open(os.path.join(RESULTS_DIR, f"judge_{version}.json"), "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
