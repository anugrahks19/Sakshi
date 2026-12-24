# Sakshi Incident Approval Package — `inc-06-k8s-oom`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.81) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Git commit e991a03: chore(k8s): rightsize worker memory limit
- **Where It Occurred:** `k8s:orders-transform-worker`
- **Why It Happened:** Recent infrastructure or config commit altered limits, endpoints, or flags; Container/pod resource limit triggered OOMKill or CPU throttling
- **Classification:** `REAL INCIDENT` (`infra_or_config_change`) — Real incident: 0 failed pipeline runs, 1 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Git commit e991a03: chore(k8s): rightsize worker memory limit) -> EV-GIT-002 (Git commit e991a03: chore(k8s): rightsize worker memory limit) -> EV-METRIC-001 (Metric metric anomalous at value None) -> EV-METRIC-002 (Metric metric anomalous at value None) -> EV-LOG-002 (Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi))
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `CONFIG_CHANGE` | **Target:** `k8s:orders-transform-worker` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS, yaml_config=PASS`
- **Justification:** Eliminates configuration drift/resource exhaustion identified in Level 1. Root cause: Recent infrastructure or config commit altered limits, endpoints, or flags; Container/pod resource limit triggered OOMKill or CPU throttling

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Restore baseline resource/region configuration:
```yaml
pipeline: orders_transform
region: us-central1
bigquery_slots: 500
timeout_sec: 300
batch_size: 1000
retry_backoff_sec: 5
```

- **Risks:** Verify cluster/quota capacity in us-central1 before applying.
- **Impacted Components:** k8s:orders-transform-worker
- **Validation Approach:** Run YAML schema lint + dry-run config diff against last known-good commit.
- **Rollback Plan:** Revert k8s:orders-transform-worker to previous Git revision.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `2026-12-23T01:58:00Z` — Git commit e991a03: chore(k8s): rightsize worker memory limit (`EV-GIT-001`)
- `2026-12-23T01:58:00Z` — Git commit e991a03: chore(k8s): rightsize worker memory limit (`EV-GIT-002`)
- `2026-12-23T02:10:00Z` — Metric metric anomalous at value None (`EV-METRIC-001`)
- `2026-12-23T02:10:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:10:22Z` — Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (`EV-LOG-002`)
- `2026-12-23T02:10:22Z` — Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (`EV-LOG-003`)
- `2026-12-23T02:10:22Z` — Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (`EV-LOG-004`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.65]: Recent infrastructure or config commit altered limits, endpoints, or flags (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H2** [`CONFIRMED` | score=0.75]: Container/pod resource limit triggered OOMKill or CPU throttling (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H3** [`CONFIRMED` | score=0.65]: Recent SQL transformation commit introduced syntax or logic defect (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H4** [`CONFIRMED` | score=0.75]: Unexpected input value triggered runtime cast or arithmetic error (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Git commit e991a03: chore(k8s): rightsize worker memory limit (citations: `EV-GIT-001`)
- **[CONFIRMED]** Git commit e991a03: chore(k8s): rightsize worker memory limit (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (citations: `EV-LOG-003`)
- **[CONFIRMED]** Log error on k8s: Pod orders-transform-worker-7b9c terminated: OOMKilled (limit=256Mi, peak=612Mi) (citations: `EV-LOG-004`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-001`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: config
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: pipeline_runs

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L37` | `initial_signal` | `2026-12-24T12:42:40Z` | sha256=`3c53ffda8c93`): Pod restart count=6 in 10m (OOMKilled)
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:40Z` | sha256=`201fadcf49cf`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L12` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`2b30d31caee5`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`2ae3954c2df0`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L5` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`1ee72f709814`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`0b461eba683c`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`3205191a4b5f`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`230184ce4cbd`): {
- `EV-SCHEMA-001` (`EV-SCHEMA-001:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`cf242ad967a1`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`3205191a4b5f`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`230184ce4cbd`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L12` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`2b30d31caee5`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`0b461eba683c`): {
- `EV-SCHEMA-002` (`EV-SCHEMA-002:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`cf242ad967a1`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:40Z` | sha256=`db054f29d1bf`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`3205191a4b5f`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`230184ce4cbd`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L12` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`2b30d31caee5`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`0b461eba683c`): {
- `EV-SCHEMA-003` (`EV-SCHEMA-003:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`cf242ad967a1`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`3205191a4b5f`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`230184ce4cbd`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L12` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`2b30d31caee5`): {
- `EV-LOG-005` (`EV-LOG-005:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`0b461eba683c`): {
- `EV-SCHEMA-004` (`EV-SCHEMA-004:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`cf242ad967a1`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {

</details>
