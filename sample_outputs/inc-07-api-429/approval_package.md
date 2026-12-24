# Sakshi Incident Approval Package — `inc-07-api-429`

> **Status:** `DIAGNOSED` | **Severity:** `SEV2` | **Confidence:** `HIGH` (0.74) | **HITL Gate:** `PENDING` | **Execution:** `READ-ONLY / NOT_APPLIED`

**Hallucination Interception:** Stripped `0` unverified claim(s) -> re-grounded

## One-Screen Summary
- **What Went Wrong:** Recent code/config change
- **Where It Occurred:** `service:orders_api`
- **Why It Happened:** Traffic burst or retry storm exhausted API rate-limit quota (HTTP 429); Recent DAG or orchestration config deployment
- **Classification:** `REAL INCIDENT` (`api_failures_rate_limits`) — Real incident: 0 failed pipeline runs, 2 error logs, 1 anomalous metrics, 0 downstream components in blast radius.
- **Causal Chain:** EV-GIT-001 (Recent code/config change) -> EV-GIT-002 (Recent code/config change) -> EV-METRIC-001 (Metric metric anomalous at value None) -> EV-METRIC-002 (Metric metric anomalous at value None) -> EV-LOG-001 (Log error on orders_api: Upstream api:shipping_rates returned HTTP 429 Too Many Requests (Retry-After: 60))
- **Verifiers:** Stage 1 `PASS` | Stage 2 Entailment `PARTIAL` | Contradictions `NONE`

### Why NOT B? (Falsification Receipt)
- **Runner-Up Hypothesis Ruled Out:** Upstream dependency latency spike caused cascading timeouts
- **Disproving Metric:** `No corroborating telemetry found across 6 retrieved spans` (Evidence: `EV-GIT-001`)
- **Evidence Bundle SHA-256:** `b4bd191ec8a232278e91a2d69f273e8ddbee23574126da0ced2a650570c3672a`

## Proposed Remediation (`NOT_APPLIED` — Advisory Only)
- **Action Type:** `WAIT` | **Target:** `service:orders_api` | **Safety Linter:** `PASS`
- **Validators:** `safety_linter=PASS`
- **Justification:** External dependency is rate-limiting (HTTP 429); immediate retries amplify failure. Root cause: Traffic burst or retry storm exhausted API rate-limit quota (HTTP 429); Recent DAG or orchestration config deployment

### Proposed Change (NOT APPLIED)
PROPOSED (NOT APPLIED) — Respect upstream Retry-After window (WAIT) and enable jittered exponential backoff (retry_backoff_sec >= 5) before replaying failed requests.

- **Risks:** Short-term ingestion delay while upstream rate-limit window resets.
- **Impacted Components:** service:orders_api
- **Validation Approach:** Monitor upstream 429 rate returning <1% before resuming batch replay.
- **Rollback Plan:** Disable backoff override if upstream confirms quota increase.

## Human Approval Gate (Mandatory Boundary)
- **Gate Status:** `PENDING` (`auto_execute_on_approve=False`)
- **Allowed Actions:** APPROVE, REJECT, REQUEST_MORE_INVESTIGATION

<details>
<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>

### Incident Timeline
- `` — Recent code/config change (`EV-GIT-001`)
- `` — Recent code/config change (`EV-GIT-002`)
- `2026-12-23T02:20:00Z` — Metric metric anomalous at value None (`EV-METRIC-001`)
- `2026-12-23T02:20:00Z` — Metric metric anomalous at value None (`EV-METRIC-002`)
- `2026-12-23T02:20:11Z` — Log error on orders_api: Upstream api:shipping_rates returned HTTP 429 Too Many Requests (Retry-After: 60) (`EV-LOG-001`)
- `2026-12-23T02:20:11Z` — Log error on orders_api: Upstream api:shipping_rates returned HTTP 429 Too Many Requests (Retry-After: 60) (`EV-LOG-002`)
- `2026-12-23T02:20:12Z` — Log error on orders_api: Immediate retry loop triggered; retry_backoff_sec=0 (`EV-LOG-001`)

### Evaluated Hypotheses
- **H1** [`CONFIRMED` | score=0.85]: Traffic burst or retry storm exhausted API rate-limit quota (HTTP 429) (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)
- **H2** [`REJECTED` | score=0.20]: Upstream dependency latency spike caused cascading timeouts (evidence: ``)
- **H3** [`REJECTED` | score=0.20]: Upstream task or sensor failure cascading downstream (evidence: ``)
- **H4** [`CONFIRMED` | score=0.75]: Recent DAG or orchestration config deployment (evidence: `EV-GIT-001, EV-GIT-002, EV-LOG-001`)

### Confirmed Findings vs. Assumptions vs. Missing Evidence
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-001`)
- **[CONFIRMED]** Recent code/config change (citations: `EV-GIT-002`)
- **[CONFIRMED]** Log error on orders_api: Upstream api:shipping_rates returned HTTP 429 Too Many Requests (Retry-After: 60) (citations: `EV-LOG-001`)
- **[CONFIRMED]** Log error on orders_api: Immediate retry loop triggered; retry_backoff_sec=0 (citations: `EV-LOG-001`)
- **[CONFIRMED]** Log error on orders_api: Upstream api:shipping_rates returned HTTP 429 Too Many Requests (Retry-After: 60) (citations: `EV-LOG-002`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-001`)
- **[CONFIRMED]** Metric metric anomalous at value None (citations: `EV-METRIC-002`)
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: graph
- **[MISSING / LIMITATION]** Missing corroborating evidence for modality: pipeline_runs

### Retrieved Evidence References
- `EV-ALERT-001` (`EV-ALERT-001:L1-L36` | `initial_signal` | `2026-12-24T12:42:40Z` | sha256=`feecb4e1a814`): 5xx error rate spiked to 42% (baseline 0.2%)
- `EV-GRAPH-001` (`EV-GRAPH-001:L1-L7` | `get_dependency_graph` | `2026-12-24T12:42:40Z` | sha256=`871dcf74a654`): {
- `EV-METRIC-001` (`EV-METRIC-001:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`53fbedf06554`): {
- `EV-PIPE-001` (`EV-PIPE-001:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`f81b03054d6c`): {
- `EV-LOG-001` (`EV-LOG-001:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`d9018bb82e2c`): {
- `EV-CLOUD-001` (`EV-CLOUD-001:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-001` (`EV-CFG-001:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`721eae75e10f`): {
- `EV-GIT-001` (`EV-GIT-001:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`213b993d5980`): {
- `EV-LOG-002` (`EV-LOG-002:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`a5019fe4eecf`): {
- `EV-METRIC-002` (`EV-METRIC-002:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`53fbedf06554`): {
- `EV-CLOUD-002` (`EV-CLOUD-002:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-002` (`EV-CFG-002:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`721eae75e10f`): {
- `EV-PIPE-002` (`EV-PIPE-002:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-002` (`EV-GIT-002:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`213b993d5980`): {
- `EV-PAST-001` (`EV-PAST-001:L1-L5` | `search_past_incidents` | `2026-12-24T12:42:40Z` | sha256=`a956c5d03c02`): {
- `EV-LOG-003` (`EV-LOG-003:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`a5019fe4eecf`): {
- `EV-METRIC-003` (`EV-METRIC-003:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`53fbedf06554`): {
- `EV-CLOUD-003` (`EV-CLOUD-003:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-003` (`EV-CFG-003:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`721eae75e10f`): {
- `EV-PIPE-003` (`EV-PIPE-003:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-003` (`EV-GIT-003:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`213b993d5980`): {
- `EV-LOG-004` (`EV-LOG-004:L1-L20` | `query_logs` | `2026-12-24T12:42:40Z` | sha256=`a5019fe4eecf`): {
- `EV-METRIC-004` (`EV-METRIC-004:L1-L13` | `query_metrics` | `2026-12-24T12:42:40Z` | sha256=`53fbedf06554`): {
- `EV-CLOUD-004` (`EV-CLOUD-004:L1-L4` | `check_cloud_status` | `2026-12-24T12:42:40Z` | sha256=`4098866fde5f`): {
- `EV-CFG-004` (`EV-CFG-004:L1-L5` | `read_config` | `2026-12-24T12:42:40Z` | sha256=`721eae75e10f`): {
- `EV-PIPE-004` (`EV-PIPE-004:L1-L5` | `get_pipeline_runs` | `2026-12-24T12:42:40Z` | sha256=`eb5730e3e184`): {
- `EV-GIT-004` (`EV-GIT-004:L1-L5` | `git_log_diff` | `2026-12-24T12:42:40Z` | sha256=`213b993d5980`): {

</details>
