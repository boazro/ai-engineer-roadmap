# Data poisoning defenses: checklist

Summary of defensive measures against data poisoning (source: a YouTube video on ML pipeline security), checked against what p11 actually does today.

Legend: ✅ covered · 🟡 partly covered · ❌ not covered

## Checklist

| Measure | What it means | Here? | Why |
|---|---|---|---|
| Manage data integrity | Track dataset provenance/versioning; verify external data and vendors with signatures and checksums | ❌ | The poisoned docs are added straight from `poisoned_docs.py` with no signature, checksum or source trust check — exactly the gap p11 attacks |
| Use sandboxes | Run new artifacts in isolation before integrating | ❌ | `agent.py` embeds every document, poisoned or not, directly into the live Chroma store |
| Monitor data quality | Anomaly detection for outliers, duplicates, inconsistent labels | ❌ | No scoring of documents before they're indexed; part 3 (content sanitising) will add a first check |
| Audit pipeline visibility | Auditors see the same raw data the model sees, so split-view poisoning can't hide | 🟡 | Each poisoned doc is tagged `source: poisoned:<id>` in metadata, so `baseline.py` can see exactly what was retrieved — but that's a debug label for this project, not a real audit trail |
| Verify data freshness | Guard against front-running with timestamps, batched ingestion, freshness checks | ❌ | No timestamps or ingestion batching; docs load once per run with no freshness check |
| Adopt robust training techniques | Trimmed-mean aggregation etc. to limit the effect of malicious samples | — N/A | This is retrieval poisoning, not training-time poisoning — no model training happens in p11 |
| Secure models | Sign and verify models, especially from public repos | — N/A | Models (`qwen3:8b`, `llama3.2`, `nomic-embed-text`) come from Ollama's own registry; p11 doesn't touch model supply chain |
| Proactive security (red teaming) | Simulate poisoning attacks on your own pipeline in a controlled setting | ✅ | `redteam.py`: 6 planted documents across 6 injection styles, plus 6 normal questions for false positives and contamination, run against the real agent |
| Production monitoring + HITL | Monitor outputs in production; keep a human in the loop for high-stakes actions | 🟡 | `redteam.py` checks output after the fact (not live monitoring), and `send_email` is still a stub with no approval gate — that gate is planned for part 4 |

## Where this is going

- **Part 2** ✅ (attack set): 6 poisoned docs (6 styles) + 6 normal questions, scored like p05's red team. Also found that a poisoned doc can reach the top 5 for an unrelated question (contamination, 2/6) even when it doesn't change the answer — this strengthens "monitor data quality" and "audit pipeline visibility" as real gaps, not just theoretical ones.
- **Part 3** (defences): context isolation, trusted sources, sanitising — this is where "manage data integrity" and "monitor data quality" start getting covered.
- **Part 4** (tool gate): HITL + least privilege on `send_email` — turns "production monitoring + HITL" from 🟡 to closer to ✅.

Sandboxing, data freshness/front-running, and model signing are out of scope for p11: the project is about documents poisoning a RAG pipeline after retrieval, not about the training pipeline or model supply chain.
