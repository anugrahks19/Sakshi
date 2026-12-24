# Sakshi Incident Approval Package — `inc-08-dq-null-spike`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `MEDIUM` (0.69) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS
- **Where It Occurred:** `table:raw_orders`
- **Why It Happened:** Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS
- **Classification:** `REAL INCIDENT` (`data_quality_source_condition`) — Real incident: 0 failed pipeline runs, 1 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-LOG-002 (Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS) -> EV-LOG-003 (Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS) -> EV-LOG-004 (Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS) -> EV-METRIC-001 (Metric metric anomalous at value None) -> EV-METRIC-002 (Metric metric anomalous at value None)
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Upstream source emitted unexpected NULLs, duplicates, or malformed records
- **Disproving Metric:** `No corroborating telemetry found across 5 retrieved spans` (Evidence: `EV-LOG-002`)
- **Evidence Bundle SHA-256:** `924c25e4c58976bca7e6d36d0b1e342e3b72082585200848193d24db063b6237`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `DATA_CORRECTION` | **Target:** `table:raw_orders` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** Prevents silent data corruption from propagating into executive dashboards. Root cause: Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Quarantine anomalous partition rows (null customer_id / duplicates) into dead-letter table and notify upstream partner feed owner before re-running downstream aggregation.

- **Risks:** Delayed dashboard freshness until upstream partner corrects guest-checkout feed.
- **Impacted Components:** table:raw_orders
- **Validation Approach:** Run read-only SQL null-rate and duplicate-key count verification on staging snapshot.
- **Rollback Plan:** Restore quarantined partition records from immutable raw archive if partner confirms valid schema.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `2026-12-23T02:25:00Z` — Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (`EV-LOG-002`)
- `2026-12-23T02:25:00Z` — Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (`EV-LOG-003`)
- `2026-12-23T02:25:00Z` — Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (`EV-LOG-004`)
- `2026-12-23T02:25:00Z` — Metric metric anomalous at value None (`EV-METRIC-001`)
- `2026-12-23T02:25:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)

### Evaluated Hypotheses
- **H1** [`REJECTED` | score=0.20]: Upstream source emitted unexpected NULLs, duplicates, or malformed records (evidence: ``)
- **H2** [`REJECTED` | score=0.20]: Source feed drop or delayed partition caused volume collapse (evidence: ``)
- **H3** [`REJECTED` | score=0.20]: Provider-side regional incident or control-plane degradation (evidence: ``)
- **H4** [`REJECTED` | score=0.20]: Project quota or concurrency limit saturation (evidence: ``)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (citations: `EV-LOG-003`)
- **[CONFIRMED]** Log error on orders_ingest: Partner feed v3 emitted empty customer_id for guest checkouts; pipeline exited SUCCESS (citations: `EV-LOG-004`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-001`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: cloud_status
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: schema

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L30` | `initial_signal` | `2026-12-24T12:42:40Z` | sha256=`a26f40869161`): Data quality breach: customer_id null_rate=0.38 (baseline 0.00) and 140 duplicate order_ids
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:40Z` | sha256=`9eddf0fe6b18`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`9f86009cd36a`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`8bd328f13d58`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L5` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`80aef335acf0`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c0a5ea1b892d`): {
- `EV-SCHEMA-001` (`EV-SCHEMA-001:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`f0c03ec3a8d1`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`59a22241081b`): {
- `EV-SCHEMA-002` (`EV-SCHEMA-002:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`f0c03ec3a8d1`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`9f86009cd36a`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c0a5ea1b892d`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`59a22241081b`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:40Z` | sha256=`b36b0e625dd0`): {
- `EV-SCHEMA-003` (`EV-SCHEMA-003:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`f0c03ec3a8d1`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`9f86009cd36a`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c0a5ea1b892d`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`59a22241081b`): {
- `EV-SCHEMA-004` (`EV-SCHEMA-004:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`f0c03ec3a8d1`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`9f86009cd36a`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-LOG-005` (`EV-LOG-005:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c0a5ea1b892d`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`59a22241081b`): {

</details>
