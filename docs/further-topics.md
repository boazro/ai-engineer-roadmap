# Further topics: AI ethics, security and governance

Stage A: what three sources teach, what this repo already covers, what to learn first, and a sensible order.

## Sources

| # | Source | Focus |
|---|---|---|
| S1 | Udacity, *Ethical AI* (cd1827): 5 lessons + 1 project | Fairness, bias, explainability, model cards |
| S2 | Udemy, *AI Security & Governance Masterclass* (26 sections, 159 lectures) | Attack and defend LLM apps, governance frameworks |
| S3 | Screenshots: a course's Module 4 *Governance in Practice*, Module 5 *AI Implementation Strategies*, and an article *Application-Orchestrated vs LLM-Orchestrated Tool Use* | Governance process, risk, agent design patterns |

| S4 | Lecture lists that came with the links (course unknown): AI lifecycle, data governance, regulation. The jailbreak list belongs to S2 | Process, data, law |

Note: only the first 10 of the 26 Udemy sections are visible without buying the course. The rest comes from the course description.

Legend: ✅ covered · 🟡 partly covered · ❌ not covered

## A–C. Topics, coverage, prerequisites

### 1. Agent design patterns

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| App-orchestrated tool use (code owns the flow, LLM is one step with structured output) | S3 | ✅ p10 `app_orchestrated.py` | Pydantic / JSON Schema structured output |
| LLM-orchestrated tool use (agent loop picks tools) | S3 | ✅ p00–p04 (`create_agent`) | — |
| Pros and cons: testability, cost, HITL, audit, recovery | S3 | ✅ p10 parts 4–6 (`compare.py`, tests, `failures.py`) | — |
| Structured Output pattern | S3 | ✅ p10 `structured.py` | Pydantic |

### 2. AI threats and attacks (OWASP LLM Top 10)

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| OWASP Top 10 for LLM apps | S2 | 🟡 p05 covers a few items, no full mapping | — |
| Direct prompt injection, jailbreaks | S2 | ✅ p05 `redteam.py`, `input_guard.py` | — |
| Jailbreak styles: role-play, encoding (base64 etc.), multi-turn | S2 | 🟡 p05 is single-turn; encoding and multi-turn not tested | — |
| Prompt risk analyzer with a score (not just block/allow) | S2 | ❌ p05 gives a yes/no answer | — |
| Indirect injection / RAG document poisoning | S2 | ❌ | RAG (p02) |
| Memory poisoning | S2 | ❌ | Agent memory (p04) |
| Tool parameter injection, excessive permissions | S2 | 🟡 p05 read-only SQL user | — |
| Cyberattacks from agentic AI | S3 | ❌ | — |
| Red teaming | S2, S3 | 🟡 p05 (20 hand-written attacks) | An automated scanner, e.g. garak or promptfoo (free) |

### 3. Defences

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Prompt validation, risk scoring, content filtering | S2 | 🟡 p05 input/output guards, no risk score | — |
| RAG defences: trusted sources, context isolation, sanitising | S2 | ❌ | p02 |
| Tool security: input validation, least privilege, human approval | S2 | ✅ p04 HITL, p05 SQL guard | — |
| Memory write validation and approval | S2 | ❌ | p04 |
| Agent action validation, traceable execution | S2 | 🟡 p01 traces, p04 HITL | — |
| One AI Security Gateway in front of prompts, RAG, tools, memory | S2 | ❌ | **Server side**: FastAPI middleware (p06 has the basics), a proxy pattern |
| Docker, logging, audit trail, incident response | S2 | 🟡 p06 deploy and JSON logs; no audit trail or incident runbook | Append-only audit storage (Postgres) |

### 4. Fairness and bias (classic ML)

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Types of bias and harm | S1 | ❌ | — |
| Fairness metrics (demographic parity, equalised odds) | S1 | ❌ | **pandas, scikit-learn, training a tabular model** (new to this repo) |
| Bias mitigation (reweighing, threshold tuning) | S1 | ❌ | Fairlearn or AIF360 (free) |
| Bias in LLM outputs | S1 | ❌ | Evals (p07) |

### 5. Transparency and explainability

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Explainability (SHAP, LIME) | S1 | ❌ | scikit-learn model (see 4) |
| Citations as LLM transparency | — | ✅ p02 `citation.py` | — |
| Model cards | S1, S2 | ❌ (p09 LoRA is a natural place) | — |
| Documentation across the lifecycle | S3 | 🟡 READMEs and ADRs | — |

### 6. Monitoring and evaluation for governance

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Model evaluation dashboards | S2 | ✅ p07 evals, p01 baseline | — |
| Drift monitoring | S2 | ❌ | Evals (p07) + time series in Prometheus/Grafana (p06) |
| Usage and cost analytics | S2 | 🟡 p01 metrics, p08 cost | Grafana dashboards |
| Agent observability | S2 | ✅ p01 | — |
| Guardrail effectiveness | S2 | ✅ p05 (block rate, false positives) | — |

### 6b. AI lifecycle with checkpoints (S4)

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Responsible design from day one | S4 | ❌ | — |
| Technical and ethical validation before release | S4 | 🟡 p07 eval gate is technical only | — |
| Controlled deployment and supervision | S4 | 🟡 p06 deploy and alerts; rollouts skipped | Kubernetes rollouts / canary |
| Maintenance, updates and retiring models | S4 | ❌ | Model registry / versioning |
| Mandatory checkpoints between phases | S4 | 🟡 p07 `gate.py` blocks a bad release | CI (GitHub Actions, free) |

### 6c. Data governance (S4)

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Where training data comes from, and its licences | S4 | ❌ (relevant to p09 and SciFact) | — |
| Data bias and mitigation | S4, S1 | ❌ | See section 4 |
| Consent, data protection, traceability (lineage) | S4 | 🟡 p05 PII checks only | — |
| Monitoring the model through its data | S4 | ❌ | Drift (section 6) |
| Written reason for choosing each training set | S4 | ❌ | Datasheets for datasets |

### 7. Governance process and frameworks

| Topic | Source | In repo? | Learn first |
|---|---|---|---|
| Trustworthy AI Cycle; 12 trust questions | S3 | ❌ | — (reading, not code) |
| Build vs buy | S3 | ❌ | — |
| Risk management, three lines of defence | S3 | ❌ | — |
| AI inventory / registry | S2 | ❌ | A small database + API (Postgres, FastAPI) |
| NIST AI RMF, ISO/IEC 42001, EU AI Act, mapping controls | S1, S2 | ❌ | Reading the framework texts (free) |
| EU AI Act risk tiers and duties; GDPR | S4 | ❌ | — |
| US approach (spread across states and agencies) and China (technical rules, state control) | S4 | ❌ | — |
| Complying without slowing down; documentation as step one | S4 | 🟡 READMEs and ADRs | — |
| AI impact assessment, approvals, exceptions | S2 | ❌ | — |
| Policy management, control evidence | S2 | ❌ | Policy-as-code is optional (e.g. OPA) |
| KPIs, KRIs, executive reporting | S2 | ❌ | Dashboards (Grafana or Streamlit) |
| Governance Command Center (capstone) | S2 | ❌ | **Front end** for dashboards: Streamlit is the quickest; everything above |

## Summary of prerequisites new to this repo

1. **pandas + scikit-learn**: needed only for the fairness and SHAP part (4, 5). The repo is LLM-only so far.
2. **Fairlearn / SHAP**: free Python libraries.
3. **FastAPI middleware / proxy pattern**: for the security gateway. p06 already has a server, so this is a step up, not new ground.
4. **Dashboards (Grafana or Streamlit)**: for governance and drift. Prometheus already exists in p06.
5. **Reading frameworks**: NIST AI RMF, EU AI Act, ISO 42001. No code.

## D. Suggested order

Each step builds on the previous one and on existing projects. For each step: **Already covered** = what earlier projects taught (reuse it), **New** = what this step adds.

### 1. Agent design patterns (S3)
- **Already covered:** LLM-orchestrated agent loop with `create_agent` (p00–p04); a hand-built graph (p04 `graph_by_hand.py`); a narrow single-tool agent (p05 `sql_agent.py`); HITL approval (p04).
- **New:** app-orchestrated tool use with structured output; building the same task both ways; comparing them on testability, cost, latency, audit and failure recovery.

### 2. OWASP LLM Top 10 map (S2)
- **Already covered:** prompt injection and output guards (p05); least-privilege SQL user (p05); PII checks (p05); rate limit and auth (p06).
- **New:** the full OWASP list; mapping each item to p00–p08; a list of gaps.

### 3. Jailbreaks, round two (S2)
- **Already covered:** 20 hand-written single-turn attacks, input/output guards, block rate and false-positive rate (p05).
- **New:** role-play, encoding (base64 and similar) and multi-turn attacks; a prompt risk analyzer that gives a score instead of yes/no; jailbreak-resistance tests across turns.

### 4. Indirect injection and RAG poisoning (S2)
- **Already covered:** RAG pipeline, hybrid search, rerank, citations (p02); retrieval evals (p02).
- **New:** hidden instructions inside documents; poisoned retrieved context; defences: trusted sources, context isolation, content sanitising.

### 5. Memory poisoning (S2)
- **Already covered:** long-term memory across threads and HITL (p04).
- **New:** an attack that writes false facts into memory; validation and approval before a memory is saved.

### 6. Automated red teaming (S2, S3)
- **Already covered:** hand-written red-team set and its metrics (p05).
- **New:** an automated scanner (garak or promptfoo, free); comparing its findings with p05's set.

### 7. AI Security Gateway (S2)
- **Already covered:** FastAPI server, Bearer auth, rate limit (p06); guards (p05); HITL (p04).
- **New:** one middleware layer that checks prompts, RAG context, tool calls and memory writes in a single place; the proxy pattern.

### 8. Audit trail and incident response (S2)
- **Already covered:** JSON logs, traces, Prometheus alerts (p01, p06); idempotency (p06).
- **New:** an append-only audit log in Postgres; an incident runbook; fixing an incident and recording that it was fixed.

### 9. Drift monitoring and governance dashboards (S2, S4)
- **Already covered:** evals from logs and the release gate (p07); metrics and alerts (p06); cost per request (p08).
- **New:** drift over time (quality and input data); usage, cost and risk dashboards in Grafana or Streamlit; monitoring the model through its data.

### 10. Fairness and explainability (S1, S4)
- **Already covered:** nothing directly. Eval methods from p07 help with LLM bias checks.
- **New:** pandas and scikit-learn on a tabular dataset; types of bias and harm; fairness metrics; mitigation with Fairlearn; explanations with SHAP. This step stands alone, so it can move earlier or later.

### 11. Model cards and data governance (S1, S2, S4)
- **Already covered:** READMEs and ADRs as documentation; the p09 LoRA model; SciFact and Chinook as datasets.
- **New:** a model card for p09; a datasheet for its training set (source, licence, why it was picked); consent and data lineage.

### 12. Lifecycle checkpoints (S3, S4)
- **Already covered:** the release gate (p07 `gate.py`); Kubernetes deploy and probes (p06).
- **New:** the gate as a required CI check (GitHub Actions, free); rollouts (skipped in p06); model versioning and retiring old models; ethical review next to the technical one.

### 13. Governance frameworks and regulation (S1–S4)
- **Already covered:** the controls built in steps 2–12.
- **New:** Trustworthy AI Cycle and its 12 questions; build vs buy; three lines of defence; NIST AI RMF, ISO/IEC 42001, EU AI Act risk tiers, GDPR, US and China; mapping each control to the frameworks; impact assessments, approvals, exceptions.

### 14. Capstone: AI inventory and Governance Command Center (S2)
- **Already covered:** everything above; Postgres and FastAPI (p06); dashboards (step 9).
- **New:** a registry of all models and agents; one dashboard joining telemetry, risks, controls, evidence and incidents; KPIs, KRIs and executive reporting.
