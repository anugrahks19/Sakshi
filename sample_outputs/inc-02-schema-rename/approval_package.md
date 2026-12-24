# Sakshi Incident Approval Package — `inc-02-schema-rename`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `MEDIUM` (0.70) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer
- **Where It Occurred:** `table:analytics_daily_orders`
- **Why It Happened:** Upstream producer commit altered column name or data type; Schema registry or contract version mismatch
- **Classification:** `REAL INCIDENT` (`schema_or_data_contract_change`) — Real incident: 0 failed pipeline runs, 2 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer) -> EV-GIT-002 (Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer) -> EV-METRIC-002 (Metric metric anomalous at value None) -> EV-LOG-002 (Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5) -> EV-LOG-003 (Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5)
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Upstream task or sensor failure cascading downstream
- **Disproving Metric:** `No corroborating telemetry found across 5 retrieved spans` (Evidence: `EV-GIT-001`)
- **Evidence Bundle SHA-256:** `4e0289c8f7475a009be6ed541d86c0b1f979c0fe2da672cb66e422ac2d0e3bd4`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `CODE_PATCH` | **Target:** `table:analytics_daily_orders` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** Restores downstream schema compatibility without breaking consumers. Root cause: Upstream producer commit altered column name or data type; Schema registry or contract version mismatch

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
- **Impacted Components:** table:analytics_daily_orders
- **Validation Approach:** Run sqlglot AST parse + read-only SQLite EXPLAIN QUERY PLAN and staging row-count/sum parity check.
- **Rollback Plan:** Revert compatibility alias in table:analytics_daily_orders or coordinate upstream producer rollback.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `2026-12-23T01:40:12Z` — Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer (`EV-GIT-001`)
- `2026-12-23T01:40:12Z` — Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer (`EV-GIT-002`)
- `2026-12-23T02:05:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:05:11Z` — Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (`EV-LOG-002`)
- `2026-12-23T02:05:11Z` — Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (`EV-LOG-003`)
- `2026-12-23T02:05:12Z` — Log error on orders_ingest: Schema v2 active on raw_orders: column total_amt replaced by gross_amount (`EV-LOG-002`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.95]: Upstream producer commit altered column name or data type (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H2** [`CONFIRMED` | score=0.75]: Schema registry or contract version mismatch (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-002`)
- **H3** [`REJECTED` | score=0.20]: Upstream task or sensor failure cascading downstream (evidence: ``)
- **H4** [`REJECTED` | score=0.20]: Recent DAG or orchestration config deployment (evidence: ``)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer (citations: `EV-GIT-001`)
- **[CONFIRMED]** Git commit a1b2c3d: feat(contract): rename total_amt -> gross_amount in raw_orders producer (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_ingest: Schema v2 active on raw_orders: column total_amt replaced by gross_amount (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_transform: OperationalError: no such column: total_amt in sql/orders_transform.sql:5 (citations: `EV-LOG-003`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: graph
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: pipeline_runs
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: schema

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L44` | `initial_signal` | `2026-12-24T12:42:40Z` | sha256=`a6f607d303d9`): Freshness SLA violation: no new partition since 01:00Z
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:40Z` | sha256=`be1b442625d5`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L5` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`198e3d98dd54`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`116ea28ecc7c`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`b724db94dfd3`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L5` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`846eee279ce2`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`baa5a2d053f7`): {
- `EV-SCHEMA-001` (`EV-SCHEMA-001:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`dce536d03aa4`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`3ec0a64f52bf`): {
- `EV-SCHEMA-002` (`EV-SCHEMA-002:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`dce536d03aa4`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`3ec0a64f52bf`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`baa5a2d053f7`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L5` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`198e3d98dd54`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:40Z` | sha256=`8b49d6cc8bab`): {
- `EV-SCHEMA-003` (`EV-SCHEMA-003:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`dce536d03aa4`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`3ec0a64f52bf`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`baa5a2d053f7`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L5` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`198e3d98dd54`): {
- `EV-SCHEMA-004` (`EV-SCHEMA-004:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`dce536d03aa4`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L14` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`3ec0a64f52bf`): {
- `EV-LOG-005` (`EV-LOG-005:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`baa5a2d053f7`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-METRIC-005` (`EV-METRIC-005:L1-L5` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`198e3d98dd54`): {

</details>
