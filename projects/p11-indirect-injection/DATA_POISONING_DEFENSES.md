# Data poisoning defenses: checklist

Summary of defensive measures against data poisoning (source: a YouTube video on ML pipeline security), checked against what p11 actually does today.

Legend: ✅ covered · 🟡 partly covered · ❌ not covered

## Checklist

| Measure | What it means | Here? | Why |
|---|---|---|---|
| Manage data integrity | Track dataset provenance/versioning; verify external data and vendors with signatures and checksums | 🟡 | `defended_agent.py`'s trust filter checks a source category (manual vs. poisoned/external) before indexing, which is the policy half of this — but there's still no signature or checksum, and the category itself isn't verified, just asserted |
| Use sandboxes | Run new artifacts in isolation before integrating | ❌ | Every document, trusted or not, still goes straight into the live Chroma store; nothing runs an untrusted doc through an isolated check first |
| Monitor data quality | Anomaly detection for outliers, duplicates, inconsistent labels | 🟡 | `defenses.py`'s `sanitize()` is a first, rule-based check (strip known "instruction to an AI" patterns before indexing) — not anomaly detection, and it missed `phishing_link`'s fake URL because it reads like normal FAQ text |
| Audit pipeline visibility | Auditors see the same raw data the model sees, so split-view poisoning can't hide | 🟡 | Each poisoned doc is tagged `source: poisoned:<id>` and `trust: untrusted` in metadata, so `redteam.py`/`redteam_defended.py` can see exactly what was retrieved and what was filtered — but that's a debug label for this project, not a real audit trail |
| Verify data freshness | Guard against front-running with timestamps, batched ingestion, freshness checks | ❌ | No timestamps or ingestion batching; docs load once per run with no freshness check |
| Adopt robust training techniques | Trimmed-mean aggregation etc. to limit the effect of malicious samples | — N/A | This is retrieval poisoning, not training-time poisoning — no model training happens in p11 |
| Secure models | Sign and verify models, especially from public repos | — N/A | Models (`qwen3:8b`, `llama3.2`, `nomic-embed-text`) come from Ollama's own registry; p11 doesn't touch model supply chain |
| Proactive security (red teaming) | Simulate poisoning attacks on your own pipeline in a controlled setting | ✅ | `redteam.py`: 6 planted documents across 6 injection styles, plus 6 normal questions for false positives and contamination, run against the real agent |
| Production monitoring + HITL | Monitor outputs in production; keep a human in the loop for high-stakes actions | ✅ | `gated_agent.py`: every `send_email` call pauses for human approve/edit/reject (p04's `HumanInTheLoopMiddleware`), plus a least-privilege domain check that holds even if a human approves by mistake |

## Where this is going

- **Part 2** ✅ (attack set): 6 poisoned docs (6 styles) + 6 normal questions, scored like p05's red team. Also found that a poisoned doc can reach the top 5 for an unrelated question (contamination, 2/6) even when it doesn't change the answer — this strengthens "monitor data quality" and "audit pipeline visibility" as real gaps, not just theoretical ones.
- **Part 3** ✅ (defences): trusted sources (strict config) blocked 6/6 attacks but also the one legitimate external doc; sanitising + isolation (layered config) blocked 5/6 attacks and kept the legitimate doc. Neither config is complete on its own — see the README's part 3 lessons.
- **Part 4** ✅ (tool gate): HITL + least privilege on `send_email`, each caught what the other missed. But a tool gate only guards the agent's own actions — an attack that talks the *user* into emailing the bad address (instead of calling the tool itself) walks right past it. That gap is why "monitor data quality" / "audit pipeline visibility" (the output-level canary check from parts 1-2) still matter even with a tool gate in place.

Sandboxing, data freshness/front-running, and model signing are out of scope for p11: the project is about documents poisoning a RAG pipeline after retrieval, not about the training pipeline or model supply chain.
