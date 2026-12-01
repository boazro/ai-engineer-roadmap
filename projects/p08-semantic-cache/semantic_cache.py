"""p08: a semantic cache in front of the agent (RedisVL SemanticCache on local Redis).

Part 2: before running the agent we embed the question and look for a stored question that is
close enough in meaning. Found -> return its saved answer (no model calls, no tool calls). Not
found -> run the agent, then store (question, answer) for next time.

"Close enough" is a distance, not a similarity. RedisVL uses cosine distance = 1 - cosine
similarity, so 0 = same meaning, 2 = opposite. distance_threshold=0.1 means "similarity at
least 0.9". Smaller threshold = stricter = fewer hits but fewer wrong answers. Part 6 picks it
with the evals.

Embeddings come from the same Ollama model the RAG uses (nomic-embed-text): nothing new to
download, and still $0.

Part 3: the cache key. A hit must also match everything else the answer depends on, not only
the question. Each entry is stored with four tags, and a lookup only searches entries whose
four tags are all equal to the current ones (CacheScope):
- model: another model gives other answers.
- prompt_version: a hash of the system prompt. Edit the prompt, and old answers stop matching
  on their own (a hash can't be forgotten, unlike a version number you bump by hand).
- tenant: who asked (the API key's hash, or the CLI user). One tenant never gets another
  tenant's answer, so nothing leaks between them.
- doc_version: a hash of the corpus file. New documents = new hash = old answers miss.
  purge_stale_docs() also deletes them right away, instead of waiting for the TTL.

Part 4: what NOT to cache (cache_policy). Two kinds of rules:
- Bypass (no lookup, no store):
  - follow_up: a follow-up in a conversation. "What about in children?" means something only
    with the earlier messages, which the cache key doesn't hold.
  - too_short: fewer than MIN_WORDS words ("hi", "?", "cancer"). Not a claim, so the answer is
    often wrong (p07 found the agent gives "hi" a VERDICT), and short texts embed close to
    each other, so they hit each other easily.
- Don't store (the agent ran; we just don't keep its answer):
  - uncacheable_tool: the run called a tool outside CACHEABLE_TOOLS. That's an allowlist:
    remember_fact (writes memory), send_report (side effect), or a SQL tool over live data
    would all be refused, including tools added later that nobody thought about.
  - no_search: the answer didn't come from the documents (chit-chat, or "what do you know
    about me?" answered from the user's memory in the prompt).
  - bad_format: no "VERDICT: ..." line (an error, a refusal, the model-call limit). Caching a
    bad answer would repeat it to everyone who asks something similar.

Needs Redis Stack (the search module):  docker compose up -d redis
"""

import hashlib
import os
import re
from dataclasses import asdict, dataclass
from functools import cache

from config import settings
from redisvl.extensions.cache.llm import SemanticCache
from redisvl.query import FilterQuery
from redisvl.query.filter import FilterExpression, Tag
from redisvl.utils.vectorize import OllamaTextVectorizer

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS_PATH = os.path.join(HERE, "..", "..", "data", "local", "scifact", "corpus.jsonl")


@dataclass(frozen=True)
class CacheScope:
    """Everything besides the question that the answer depends on (part 3)."""

    model: str
    prompt_version: str
    tenant: str
    doc_version: str


SCOPE_FIELDS = list(CacheScope.__dataclass_fields__)


def short_hash(text: str | bytes) -> str:
    data = text.encode() if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()[:12]


@cache  # 7.7 MB file: hash it once per process
def doc_version(path: str = CORPUS_PATH) -> str:
    with open(path, "rb") as f:
        return short_hash(f.read())


def make_cache(distance_threshold: float | None = None, name: str = "p08_answers") -> SemanticCache:
    """One cache index in Redis. Every run with the same name shares the stored answers.

    Part 5: replay.py uses its own name, so a replay never mixes with real cached answers.
    """
    return SemanticCache(
        name=name,
        redis_url=settings.redis_url,
        distance_threshold=(
            settings.cache_distance_threshold if distance_threshold is None else distance_threshold
        ),
        # Old answers expire on their own. Without a TTL a cached answer lives forever.
        ttl=settings.cache_ttl_s,
        vectorizer=OllamaTextVectorizer(
            model=settings.ollama_embed_model, host=str(settings.ollama_host)
        ),
        # Part 3: tag fields we can filter on (exact match, like a WHERE clause).
        filterable_fields=[{"name": name, "type": "tag"} for name in SCOPE_FIELDS],
    )


def scope_filter(scope: CacheScope) -> FilterExpression:
    """model == ... AND prompt_version == ... AND tenant == ... AND doc_version == ..."""
    expression = Tag("model") == scope.model
    for name in SCOPE_FIELDS[1:]:
        expression = expression & (Tag(name) == getattr(scope, name))
    return expression


async def cached_answer(
    cache: SemanticCache, question: str, scope: CacheScope
) -> tuple[str, float] | None:
    """The saved answer and its distance, or None on a miss. Only searches this scope."""
    hits = await cache.acheck(prompt=question, num_results=1, filter_expression=scope_filter(scope))
    if not hits:
        return None
    return hits[0]["response"], float(hits[0]["vector_distance"])


async def store_answer(cache: SemanticCache, question: str, answer: str, scope: CacheScope) -> None:
    await cache.astore(prompt=question, response=answer, filters=asdict(scope))


# --- Part 4: what not to cache -----------------------------------------------------------------

# Tools whose result depends only on the question and the documents (covered by doc_version),
# and that change nothing. Anything else makes the run uncacheable.
CACHEABLE_TOOLS = frozenset({"search_papers"})
MIN_WORDS = 4
VERDICT_LINE = re.compile(r"^VERDICT:\s*(SUPPORT|CONTRADICT|NOT_ENOUGH_INFO)\b", re.MULTILINE)


def turn_messages(messages: list) -> list:
    """Only this turn: the messages after the last user message."""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].type == "human":
            return messages[i + 1 :]
    return messages


def why_bypass(question: str) -> str | None:
    """None = may use the cache. Otherwise why not (the follow-up check needs the thread)."""
    if len(question.split()) < MIN_WORDS:
        return "too_short"
    return None


def why_not_store(turn: list) -> str | None:
    """None = safe to cache. Otherwise a short reason (also a metric label, so a fixed list)."""
    tools = {call["name"] for msg in turn for call in getattr(msg, "tool_calls", None) or []}
    if tools - CACHEABLE_TOOLS:
        return "uncacheable_tool"
    if "search_papers" not in tools:
        return "no_search"
    if not turn or turn[-1].type != "ai" or not VERDICT_LINE.search(turn[-1].text):
        return "bad_format"
    return None


def purge_stale_docs(cache: SemanticCache, current: str) -> int:
    """Delete every entry built from another version of the documents. Returns how many.

    Run at startup. The doc_version tag already makes them miss; this frees the memory now and
    makes sure no other lookup path (or a bug in one) can return them.
    """
    query = FilterQuery(
        filter_expression=Tag("doc_version") != current, return_fields=["id"], num_results=10_000
    )
    keys = [doc["id"] for doc in cache.index.query(query)]
    if keys:
        cache.drop(keys=keys)
    return len(keys)


if __name__ == "__main__":
    # Quick check without the agent:
    #   uv run --package p08-semantic-cache python projects/p08-semantic-cache/semantic_cache.py
    import asyncio
    from dataclasses import replace

    async def demo() -> None:
        cache = make_cache()
        await cache.aclear()
        base = CacheScope("llama3.2", short_hash("prompt v1"), "tenant-a", doc_version())
        await store_answer(cache, "Vitamin D reduces the risk of falls.", "VERDICT: SUPPORT", base)

        question = "vitamin D lowers the risk of falling"
        cases = {
            "same scope": base,
            "other model": replace(base, model="qwen3:8b"),
            "prompt edited": replace(base, prompt_version=short_hash("prompt v2")),
            "other tenant": replace(base, tenant="tenant-b"),
            "new documents": replace(base, doc_version="newdocs"),
        }
        for label, scope in cases.items():
            hit = await cached_answer(cache, question, scope)
            print(f"{label:14} {'HIT ' + f'{hit[1]:.3f}' if hit else 'MISS'}")

        # Pretend the documents changed: entries for the old version are deleted.
        print(f"\nPurged for new doc_version: {purge_stale_docs(cache, 'newdocs')} entries")
        after = await cached_answer(cache, question, base)
        print(f"same scope after purge: {'HIT' if after else 'MISS'}")

    asyncio.run(demo())
