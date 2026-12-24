# Sakshi Incident Approval Package — `inc-14-dual-root-cause`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.74) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount
- **Where It Occurred:** `dashboard:exec_revenue`
- **Why It Happened:** Upstream producer commit altered column name or data type; Service account key, OAuth token, or TLS certificate expired
- **Classification:** `REAL INCIDENT` (`schema_or_data_contract_change`) — Real incident: 0 failed pipeline runs, 2 error logs, 2 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount) -> EV-GIT-002 (Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount) -> EV-LOG-002 (Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired) -> EV-LOG-003 (Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired) -> EV-METRIC-002 (Metric metric anomalous at value None)
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Schema registry or contract version mismatch
- **Disproving Metric:** `No corroborating telemetry found across 5 retrieved spans` (Evidence: `EV-GIT-001`)
- **Evidence Bundle SHA-256:** `46add1bb07be6a43f1d27563e5dc7b5ae99247ba3e8da526077472a2b7c36b7d`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `CODE_PATCH` | **Target:** `dashboard:exec_revenue` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** Restores downstream schema compatibility without breaking consumers. Root cause: Upstream producer commit altered column name or data type; Service account key, OAuth token, or TLS certificate expired

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Minimal compatibility alias in SQL transform:
```sql
SELECT
    order_id,
    customer_id,
    substr(order_ts, 1, 10) AS order_date,
    gross_amount AS total_amt_usd,
    shipping_zone
FROM raw_orders
WHERE status != 'CANCELLED';
```

- **Risks:** Verify gross_amount semantic equivalence with prior total_amt (tax/discount inclusion).; Downstream backfill may be required for skipped partitions.
- **Impacted Components:** dashboard:exec_revenue
- **Validation Approach:** Run sqlglot AST parse + read-only SQLite EXPLAIN QUERY PLAN and staging row-count/sum parity check.
- **Rollback Plan:** Revert compatibility alias in dashboard:exec_revenue or coordinate upstream producer rollback.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `2026-12-23T01:40:12Z` — Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount (`EV-GIT-001`)
- `2026-12-23T01:40:12Z` — Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount (`EV-GIT-002`)
- `2026-12-23T02:00:04Z` — Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired (`EV-LOG-002`)
- `2026-12-23T02:00:04Z` — Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired (`EV-LOG-003`)
- `2026-12-23T02:05:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:05:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:05:11Z` — Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (`EV-LOG-002`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.85]: Upstream producer commit altered column name or data type (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H2** [`REJECTED` | score=0.20]: Schema registry or contract version mismatch (evidence: ``)
- **H3** [`REJECTED` | score=0.20]: IAM role binding or ACL policy change revoked required read/write scope (evidence: ``)
- **H4** [`CONFIRMED` | score=0.75]: Service account key, OAuth token, or TLS certificate expired (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount (citations: `EV-GIT-001`)
- **[CONFIRMED]** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> expired (citations: `EV-LOG-003`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: config
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: schema

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L49` | `initial_signal` | `2026-12-24T12:42:41Z` | sha256=`9609356e7ae4`): Freshness SLA breached and ingestion permission denied simultaneously
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:41Z` | sha256=`4530b02ecc78`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L5` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`c4c4c62e2fdd`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L18` | `query_metrics` | `2026-12-24T12:42:41Z` | sha256=`596cfcd66982`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`c2528474161a`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L5` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`b023001fed40`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`056fe104c05a`): {
- `EV-SCHEMA-001` (`EV-SCHEMA-001:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:41Z` | sha256=`8896e5e6c1bd`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`89b2d65b7834`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`3985ee6418ca`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-002` (`EV-SCHEMA-002:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:41Z` | sha256=`8896e5e6c1bd`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`89b2d65b7834`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`056fe104c05a`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`3985ee6418ca`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:41Z` | sha256=`b8a9bf2275ac`): {
- `EV-SCHEMA-003` (`EV-SCHEMA-003:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:41Z` | sha256=`8896e5e6c1bd`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`89b2d65b7834`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`056fe104c05a`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`3985ee6418ca`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-004` (`EV-SCHEMA-004:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:41Z` | sha256=`8896e5e6c1bd`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L14` | `git_log_diff` | `2026-12-24T12:42:41Z` | sha256=`89b2d65b7834`): {
- `EV-LOG-005` (`EV-LOG-005:L1-L20` | `query_logs` | `2026-12-24T12:42:41Z` | sha256=`056fe104c05a`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:41Z` | sha256=`eb5730e3e184`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:41Z` | sha256=`3985ee6418ca`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:41Z` | sha256=`4098866fde5f`): {

</details>
