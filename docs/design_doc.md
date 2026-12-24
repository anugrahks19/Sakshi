# Sakshi (AEGIS-RCA v2.1) — Technical Design Document

> **FedEx–IITM SHAASTRA 2027 Hackathon — Self-Healing Platform**  
> *Concise Technical Specification (Strictly ≤ 4 Pages, covering all 8 FAQ Q72 Topics)*

---

## 1. Overall System Architecture

**Sakshi** is a **Blueprint-First, strictly read-only, evidence-grounded Incident Intelligence Agentic Framework**. Rather than letting an unconstrained ReAct LLM decide control flow or emit unverified prose, Sakshi enforces a hard architectural split:

- **Deterministic Control Plane (Python State Machine):** Governs signal intake, graph-aware alert coalescing, bounded triage, playbook routing, OS/DB read-only tool brokering, PII scrubbing, prompt-injection scanning, evidence storage, two-stage verification, budget circuit-breakers, and the Level 2 Human-in-the-Loop (HITL) approval gate.
- **Bounded Reasoning Plane (Model-Agnostic LLM Layer):** Invoked strictly for bounded sub-tasks (hypothesis ranking, causal synthesis, remediation drafting) with pinned reproducibility settings (`temperature=0.0`, `seed=42`, `prompt_hash`, `verifier_prompt_hash`, `tool_schema_hash`). Defaults to `offline` deterministic synthesis for zero-cost offline judging and supports `gemini`, `openai`, or `ollama` via `.env`.

```text
Signal / Bundle Intake -> Graph-Aware Coalescer -> Bounded Triage -> Post-Triage Detect Gate
  -> Composable YAML Playbook Router (Top-2 of 9 Classes | <0.70 -> 00_generic_fallback.yaml)
  -> Read-Only Broker -> Telemetry-Safe Scrubber -> Injection Firewall -> Immutable Redacted Mirror (EV-*)
  -> Evidence Sufficiency & Budget Loop-Back Gate (max 3 loops, 8-min graceful checkpoint)
  -> Stage 1 (Deterministic + AST Math) & Stage 2 (Entailment + Contradiction) Verifiers
  -> Level 01 Output (12 Q59 fields, streaming reasoning_trace.jsonl, usage_declaration.json)
  -> Level 02 Hard Gate -> Multi-Domain RO Validators -> Dual Approval Package (JSON + 1-Screen UI/MD)
  -> Mandatory HITL Gate: APPROVE (SHA-256 Receipt Only) | REJECT | REQUEST_MORE_INVESTIGATION
```

---

## 2. Agentic Workflow & Orchestration

1. **Observe & Detect (Post-Triage Invariant):** Sakshi coalesces alert storms using `(time_window AND dependency_graph_connectivity)` and runs a bounded read-only triage pass (lineage, metrics, pipeline runs, logs) *before* deciding **Real Incident vs. False Alarm**. A hard control-flow invariant requires corroborating structured metric/pipeline health to declare `FALSE_ALARM`, preventing poisoned logs from suppressing real outages.
2. **Investigate (Adaptive Loop-Back):** Opens competing/compound hypotheses, traces upstream/downstream dependencies and blast radius, and checks evidence sufficiency. If evidence is thin or contradicted, the state machine logs an explicit `LOOP_BACK` event (up to 3 loops) with reformulated queries under a hard multi-metric budget breaker (8-min graceful checkpoint, 10-min hard cap, 12 LLM calls, 35 tool calls, 60k tokens).
3. **Diagnose & Verify:** Re-hydrates cited evidence snippets and runs Stage 1 + Stage 2 verification, producing a Tripartite Epistemic Output (`confirmed_findings`, `assumptions_and_hypotheses`, `missing_evidence_and_limitations`) and a **"Why NOT B?" Falsification Receipt** stamped with the evidence bundle's SHA-256 hash.
4. **Recommend & Hard HITL Gate (Level 2):** Enforces a **Level 2 Hard Gate** (`FALSE_ALARM` → `NO_OP`, `INCONCLUSIVE` → `GATHER_EVIDENCE`), validates mutating proposals strictly read-only, and stops at the human approval gate (`applied: false`, `auto_execute_on_approve: false`).

---

## 3. Investigation Framework & Playbooks

Sakshi implements a **zero-hardcoding, declarative Playbook Registry** (`playbooks/*.yaml`) validated at startup by `playbooks/schema.py`:
- **9 Specialized Failure-Class Playbooks:** `01_pipeline_failure`, `02_schema_contract`, `03_sql_transformation`, `04_cloud_service`, `05_auth_iam`, `06_infra_config`, `07_api_rate_limit`, `08_data_quality`, and `09_app_code`.
- **Composable Routing & Generic Fallback:** The router selects up to Top-2 playbooks to handle compound/cascading incidents. Whenever routing confidence falls below `0.70`, Sakshi deterministically routes to `00_generic_fallback.yaml` for unseen failure classes (Class 10+).
- **Zero Incident Hard-Coding (Rule 3):** Playbooks contain only generic structural investigation strategies (recommended tool modalities, hypothesis dimensions, corroboration rules)—never incident IDs, table names, error strings, or expected answers.

---

## 4. Data Sources & Tool Integrations

All investigation tools implement `ReadOnlyBrokerProtocol` (`src/sakshi/contracts.py`):
- `query_logs` (JSONL/service logs), `query_metrics` (KPI baselines & anomalies), `get_pipeline_runs` (execution histories), `get_dependency_graph` (upstream/downstream lineage), `read_config` (YAML/K8s/IAM configs), `git_log_diff` (commit history & diffs), `inspect_schema_dq` (schema registry & null/dup checks), `check_cloud_status` (cloud service health), and `search_past_incidents` (deferred until after fresh-telemetry hypotheses to avoid confirmation bias).
- **Local Demo Platform & Isolated Fault Injector:** `demo_platform/` provides a reproducible SQLite + JSONL + Git + KPI e-commerce/logistics platform; `fault_injector/` is 100% isolated (zero imports in `src/sakshi/`, zero ground-truth leakage) and generates 14 scenarios (9 classes + False Alarm, Prompt Injection, Weak Evidence, Unseen Class 10, and Dual Root Cause).
- **Level 2 Multi-Domain Read-Only Validators (`src/sakshi/remediation/validators.py`):** `sqlglot` AST + SQLite read-only `EXPLAIN QUERY PLAN`, Python `ast.parse` + DAG acyclicity check, YAML/K8s schema lint, IAM least-privilege JSON linter, and a deterministic Safety Linter blocking destructive primitives (`DROP`, `DELETE`, `TRUNCATE`, `rm -rf`, `--force`), verifying target entity existence, and requiring a non-empty `rollback_plan`.

---

## 5. Evidence Retrieval, Correlation & Verification Mechanisms

- **Immutable Redacted Evidence Mirror (`EV-*`):** Every retrieved tool output is scrubbed, hashed (`sha256`), and stored with a canonical `evidence_id` and `span_id`.
- **Pinned Evidence Index + Observation Masking:** To eliminate context rot (~84% of tokens in raw tool outputs), verbose tool payloads older than 2 turns are masked while a compact **Evidence Index** (`evidence_id | source | utc_ts | entities | raw_metrics | summary`) remains permanently pinned; cited snippets are re-hydrated deterministically during diagnosis.
- **Stage 1 Deterministic Verifier (0 LLM tokens):** Verifies 100% of cited `EV-*` IDs exist, normalizes ISO-8601 UTC timestamps (±1s), accepts ≥7-char Git SHAs, and checks derived arithmetic via a strict **`ast`-only parser** (never `eval()`). Strips fabricated claims and increments `unverified_claims_stripped`.
- **Stage 2 Entailment & Full-Ledger Contradiction Verifier:** Audits Citation Recall/Precision against cited spans and scans the full ledger for timeline inversions or contradicting evidence.

---

## 6. Mechanism for Adding New Failure Classes (Zero-Rewrite Extensibility)

Adding Failure Class 10+ requires **zero Python code changes**:
1. Create a new YAML file in `playbooks/` (e.g., `10_timezone_clock_skew.yaml`) specifying `class_id`, `description`, `default_tools`, `hypothesis_dimensions`, `required_modalities`, and `severity_factors`.
2. Restart or reload `PlaybookRegistry` — `playbooks/schema.py` automatically discovers and validates the new YAML schema, making it immediately available to the Composable Playbook Router.

---

## 7. Security Controls & Operational Guardrails

- **OS/DB Read-Only Enforcement (Rule 1):** SQLite connections use `file:...?mode=ro` + `PRAGMA query_only = ON`; `git_log_diff` allows only `log|diff|show` with `--` and regex-validated refs rejecting leading `-`; path traversal is blocked; any mutation attempt raises `SecurityViolationError` and logs `SECURITY_VIOLATION` in `reasoning_trace.jsonl`.
- **Universal Payload + Metadata Prompt-Injection Defense (Rule 6 / Q57):** Untrusted logs, commits, tickets, and metadata identifiers (column/branch/DAG names) are scanned pre-ingestion, wrapped in `<UNTRUSTED_DATA>` delimiters, and flagged with `INJECTION_SUSPECTED` in the trace and UI badge.
- **Telemetry-Safe Symmetric PII & Secret Scrubber (Rule 7 / Q56):** Runs on both ingress and egress using deterministic secret/PII regexes with an **observability allowlist** (preserving UUIDv4s, Git SHAs, cloud regions, service/pod names) and an in-memory-only ephemeral correlation map.
- **Hard HITL Boundary & Consent-Integrity UI (Rule 2 / Q55):** Every proposal carries `applied: false` and `status: "NOT_APPLIED"`. Clicking `APPROVE` writes an immutable SHA-256 audit receipt to `incident_state.json` only — **never executes changes**.

---

## 8. Technical Limitations & Assumptions

- **Offline Deterministic Default:** Offline mode guarantees zero-cost, 100% reproducible judging; enabling `gemini`/`openai`/`ollama` via `.env` improves natural-language synthesis on unstructured free-text tickets at the cost of minor provider-side variance.
- **Read-Only Validation Scope:** Because live mutation is strictly prohibited, Level 2 validates fixes through static analysis and read-only dry-runs (`EXPLAIN`, AST, YAML/IAM lint) rather than executing patches in production.
- **Local Adapter Scope:** Out-of-the-box connectors target local SQLite, JSONL logs, CSV/JSON metrics, and Git repos; enterprise cloud connectors (BigQuery, Cloud Logging, Airflow) plug directly into `ReadOnlyBrokerProtocol`.
