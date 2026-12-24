# Sakshi Incident Approval Package — `inc-05-iam-expired`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.77) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Recent code/config change
- **Where It Occurred:** `pipeline:orders_ingest`
- **Why It Happened:** IAM role binding or ACL policy change revoked required read/write scope; Service account key, OAuth token, or TLS certificate expired
- **Classification:** `REAL INCIDENT` (`auth_permissions_connectivity`) — Real incident: 0 failed pipeline runs, 1 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Recent code/config change) -> EV-GIT-002 (Recent code/config change) -> EV-METRIC-001 (Metric metric anomalous at value None) -> EV-LOG-002 (Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> credential expired at 2026-12-23T00:00:00Z (Bearer <REDACTED_BEARER_TOKEN_1>)) -> EV-LOG-001 (Log error on orders_ingest: PermissionDenied: missing roles/bigquery.dataEditor on dataset:raw_orders)
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `PERMISSION_CHANGE` | **Target:** `pipeline:orders_ingest` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS, iam_policy=PASS`
- **Justification:** Restores least-privilege access without granting wildcard roles. Root cause: IAM role binding or ACL policy change revoked required read/write scope; Service account key, OAuth token, or TLS certificate expired

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Rotate expired credential and enforce least-privilege IAM binding:
```json
{
  "service_account": "ingest-sa@demo.iam.gserviceaccount.com",
  "bindings": [
    {"role": "roles/bigquery.dataViewer", "resource": "dataset:raw_orders"},
    {"role": "roles/bigquery.dataEditor", "resource": "dataset:stg_orders"}
  ]
}
```

- **Risks:** Credential rotation requires secret-store sync before pipeline retry.
- **Impacted Components:** pipeline:orders_ingest
- **Validation Approach:** Validate IAM policy JSON for least-privilege compliance and run read-only dry-run auth check.
- **Rollback Plan:** Revoke newly issued token and restore prior IAM binding snapshot.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `` — Recent code/config change (`EV-GIT-001`)
- `` — Recent code/config change (`EV-GIT-002`)
- `2026-12-23T02:00:00Z` — Metric metric anomalous at value None (`EV-METRIC-001`)
- `2026-12-23T02:00:04Z` — Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> credential expired at 2026-12-23T00:00:00Z (Bearer <REDACTED_BEARER_TOKEN_1>) (`EV-LOG-002`)
- `2026-12-23T02:00:05Z` — Log error on orders_ingest: PermissionDenied: missing roles/bigquery.dataEditor on dataset:raw_orders (`EV-LOG-001`)
- `2026-12-23T02:00:05Z` — Log error on orders_ingest: PermissionDenied: missing roles/bigquery.dataEditor on dataset:raw_orders (`EV-LOG-002`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.75]: IAM role binding or ACL policy change revoked required read/write scope (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)
- **H2** [`CONFIRMED` | score=0.75]: Service account key, OAuth token, or TLS certificate expired (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)
- **H3** [`CONFIRMED` | score=0.65]: Recent SQL transformation commit introduced syntax or logic defect (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)
- **H4** [`CONFIRMED` | score=0.75]: Unexpected input value triggered runtime cast or arithmetic error (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-001`)
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on orders_ingest: PermissionDenied: missing roles/bigquery.dataEditor on dataset:raw_orders (citations: `EV-LOG-001`)
- **[CONFIRMED]** Log error on iam_auth: TokenExpiredError: <REDACTED_EMAIL_1> credential expired at 2026-12-23T00:00:00Z (Bearer <REDACTED_BEARER_TOKEN_1>) (citations: `EV-LOG-002`)
- **[CONFIRMED]** Log error on orders_ingest: PermissionDenied: missing roles/bigquery.dataEditor on dataset:raw_orders (citations: `EV-LOG-002`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-001`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: config
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: pipeline_runs

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L35` | `initial_signal` | `2026-12-24T12:42:40Z` | sha256=`908786e73116`): HTTP 403 PermissionDenied writing to raw_orders
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:40Z` | sha256=`4fdad04a9ad5`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L12` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`ed70cb2a7003`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`cc46afdd59fc`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L13` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`ac6179ddc021`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`29b1182c0b93`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`08948bbaeda4`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-001` (`EV-SCHEMA-001:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`98d48d3a7bfb`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c551ac035718`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`29b1182c0b93`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`08948bbaeda4`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-002` (`EV-SCHEMA-002:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`98d48d3a7bfb`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:40Z` | sha256=`2617ac471935`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c551ac035718`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`29b1182c0b93`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`08948bbaeda4`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-003` (`EV-SCHEMA-003:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`98d48d3a7bfb`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`c551ac035718`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`29b1182c0b93`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`08948bbaeda4`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-SCHEMA-004` (`EV-SCHEMA-004:L1-L5` | `inspect_schema_dq` | `2026-12-24T12:42:40Z` | sha256=`98d48d3a7bfb`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {

</details>
