# Sakshi Incident Approval Package — `inc-09-app-keyerror`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.77) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py
- **Where It Occurred:** `service:orders_api`
- **Why It Happened:** Recent code commit introduced unhandled exception or logic defect
- **Classification:** `REAL INCIDENT` (`framework_or_app_code_defect`) — Real incident: 0 failed pipeline runs, 1 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py) -> EV-GIT-002 (Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py) -> EV-METRIC-001 (Metric metric anomalous at value None) -> EV-METRIC-002 (Metric metric anomalous at value None) -> EV-LOG-001 (Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone')
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Library or framework dependency upgrade broke API compatibility
- **Disproving Metric:** `No corroborating telemetry found across 7 retrieved spans` (Evidence: `EV-GIT-001`)
- **Evidence Bundle SHA-256:** `25854a20aab0b296270d982a7a8bba3efc6f6f539a923907ca040be0cf885377`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `CODE_PATCH` | **Target:** `service:orders_api` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** Prevents unhandled KeyError crash on payloads omitting optional fields. Root cause: Recent code commit introduced unhandled exception or logic defect

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Defensive key lookup with safe fallback:
```python
def normalize_order_payload(payload: dict) -> dict:
    zone = payload.get("shipping_zone", "UNKNOWN")
    return {
        "order_id": payload["order_id"],
        "total_amt": float(payload["total_amt"]),
        "shipping_zone": zone,
    }
```

- **Risks:** Orders missing shipping_zone will map to 'UNKNOWN'; confirm downstream analytics filter.
- **Impacted Components:** service:orders_api
- **Validation Approach:** Run Python ast.parse syntax check + unit tests covering missing shipping_zone.
- **Rollback Plan:** Revert patch in service:orders_api via standard Git revert PR.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `2026-12-23T02:10:00Z` — Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py (`EV-GIT-001`)
- `2026-12-23T02:10:00Z` — Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py (`EV-GIT-002`)
- `2026-12-23T02:16:00Z` — Metric metric anomalous at value None (`EV-METRIC-001`)
- `2026-12-23T02:16:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:16:04Z` — Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (`EV-LOG-001`)
- `2026-12-23T02:16:04Z` — Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (`EV-LOG-002`)
- `2026-12-23T02:16:04Z` — Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (`EV-LOG-003`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.65]: Recent code commit introduced unhandled exception or logic defect (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)
- **H2** [`REJECTED` | score=0.20]: Library or framework dependency upgrade broke API compatibility (evidence: ``)
- **H3** [`REJECTED` | score=0.20]: Traffic burst or retry storm exhausted API rate-limit quota (HTTP 429) (evidence: ``)
- **H4** [`REJECTED` | score=0.20]: Upstream dependency latency spike caused cascading timeouts (evidence: ``)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py (citations: `EV-GIT-001`)
- **[CONFIRMED]** Git commit f3319b0: refactor: strict shipping_zone lookup in orders_api.py (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (citations: `EV-LOG-001`)
- **[CONFIRMED]** Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_api: Traceback: app/orders_api.py line 4 in normalize_order_payload: KeyError: 'shipping_zone' (citations: `EV-LOG-003`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-001`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: graph
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: pipeline_runs

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L37` | `initial_signal` | `2026-12-24T12:42:41Z` | sha256=`dd4888229b6e`): Unhandled KeyError exception rate 28% on POST /v1/orders
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:41Z` | sha256=`871dcf74a654`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L12` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`5a5fd4b2e420`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`f81b03054d6c`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L13` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`bbbbfe4fd883`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`19cb436367d0`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`721eae75e10f`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L13` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`4b5222dc349a`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`19cb436367d0`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L12` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`5a5fd4b2e420`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`721eae75e10f`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:41Z` | sha256=`95651c6ebf1c`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L13` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`4b5222dc349a`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`19cb436367d0`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L12` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`5a5fd4b2e420`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`721eae75e10f`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L13` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`4b5222dc349a`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`19cb436367d0`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L12` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`5a5fd4b2e420`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`721eae75e10f`): {

</details>
