# Sakshi Incident Approval Package — `inc-13-dst-clock-skew`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.82) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Recent code/config change
- **Where It Occurred:** `table:analytics_daily_orders`
- **Why It Happened:** Upstream dependency or recent change propagation
- **Classification:** `REAL INCIDENT` (`generic_fallback`) — Real incident: 0 failed pipeline runs, 1 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Recent code/config change) -> EV-GIT-002 (Recent code/config change) -> EV-METRIC-002 (Metric metric anomalous at value None) -> EV-LOG-002 (Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600) -> EV-LOG-003 (Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600)
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Resource saturation or infrastructure degradation
- **Disproving Metric:** `No corroborating telemetry found across 6 retrieved spans` (Evidence: `EV-GIT-001`)
- **Evidence Bundle SHA-256:** `ade61d9641e98a8b76fcb7a0a6c834d121b2b39d935bb3d7119476cd2ab87588`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `ESCALATE` | **Target:** `table:analytics_daily_orders` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** Novel or compound failure class (generic_fallback) warrants human-reviewed remediation plan.

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Escalate to domain on-call with verified causal chain for 'generic_fallback': Upstream dependency or recent change propagation. Coordinate targeted fix after verifying upstream/downstream blast radius.

- **Risks:** Unverified automated config changes on unseen failure classes risk widening blast radius.
- **Impacted Components:** table:analytics_daily_orders
- **Validation Approach:** Confirm anomaly metrics return to 24h baseline in staging before production rollout.
- **Rollback Plan:** No automated mutation proposed; maintain current read-only baseline until engineer sign-off.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `` — Recent code/config change (`EV-GIT-001`)
- `` — Recent code/config change (`EV-GIT-002`)
- `2026-12-23T02:35:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:36:10Z` — Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (`EV-LOG-002`)
- `2026-12-23T02:36:10Z` — Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (`EV-LOG-003`)
- `2026-12-23T02:36:10Z` — Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (`EV-LOG-004`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.75]: Upstream dependency or recent change propagation (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H2** [`REJECTED` | score=0.20]: Resource saturation or infrastructure degradation (evidence: ``)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-001`)
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (citations: `EV-LOG-003`)
- **[CONFIRMED]** Log error on orders_transform: 412 late-window events computed negative delivery_duration_sec=-3600 (citations: `EV-LOG-004`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: graph

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L35` | `initial_signal` | `2026-12-24T12:42:41Z` | sha256=`9ba8359e6955`): Anomaly: 412 orders show negative delivery_duration_sec (-3600s) after host NTP/DST drift
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:41Z` | sha256=`be1b442625d5`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L5` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`198e3d98dd54`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L12` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`4680cb8750c4`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`b724db94dfd3`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L5` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`846eee279ce2`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`b87bc9fd91dd`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L5` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`213b993d5980`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`b87bc9fd91dd`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L5` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`198e3d98dd54`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L5` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`213b993d5980`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:41Z` | sha256=`260e6665deca`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`b87bc9fd91dd`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L5` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`198e3d98dd54`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L5` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`213b993d5980`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-LOG-005` (`EV-LOG-005:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`b87bc9fd91dd`): {
- `EV-METRIC-005` (`EV-METRIC-005:L1-L5` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`198e3d98dd54`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L5` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`213b993d5980`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {

</details>
