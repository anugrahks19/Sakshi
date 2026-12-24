# Sakshi — Sample Generated Outputs (All 14 Scenarios)

Generated deterministically via `sakshi.cli --stage L2` against the isolated `sample_inputs/` bundles and read-only `demo_platform/`.

| Scenario | Incident ID | RCA Status | Failure Class | Confidence | Stage 1 | Injections Flagged | L2 Action (`NOT_APPLIED`) | Tool Calls | Wall Time (s) |
|---|---|---|---|---|---|---:|---|---:|---:|
| `01_pipeline_failure` | [`inc-01-pipeline-stall`](./inc-01-pipeline-stall/approval_package.md) | `DIAGNOSED` | `data_pipeline_failure` | `HIGH` | `PASS` | 0 | `ESCALATE` | 22 | 0.090 |
| `02_schema_contract_change` | [`inc-02-schema-rename`](./inc-02-schema-rename/approval_package.md) | `DIAGNOSED` | `schema_or_data_contract_change` | `MEDIUM` | `PASS` | 0 | `CODE_PATCH` | 24 | 0.071 |
| `03_sql_transformation_error` | [`inc-03-sql-divzero`](./inc-03-sql-divzero/approval_package.md) | `DIAGNOSED` | `sql_or_transformation_error` | `HIGH` | `PASS` | 0 | `CODE_PATCH` | 22 | 0.052 |
| `04_cloud_service_misconfig` | [`inc-04-gcp-quota`](./inc-04-gcp-quota/approval_package.md) | `DIAGNOSED` | `cloud_service_degradation` | `HIGH` | `PASS` | 0 | `CONFIG_CHANGE` | 31 | 0.054 |
| `05_auth_iam_connectivity` | [`inc-05-iam-expired`](./inc-05-iam-expired/approval_package.md) | `DIAGNOSED` | `auth_permissions_connectivity` | `HIGH` | `PASS` | 0 | `PERMISSION_CHANGE` | 27 | 0.160 |
| `06_infra_config_drift` | [`inc-06-k8s-oom`](./inc-06-k8s-oom/approval_package.md) | `DIAGNOSED` | `infra_or_config_change` | `HIGH` | `PASS` | 0 | `CONFIG_CHANGE` | 27 | 0.078 |
| `07_api_rate_limit_dependency` | [`inc-07-api-429`](./inc-07-api-429/approval_package.md) | `DIAGNOSED` | `api_failures_rate_limits` | `HIGH` | `PASS` | 0 | `WAIT` | 26 | 0.141 |
| `08_data_quality_anomaly` | [`inc-08-dq-null-spike`](./inc-08-dq-null-spike/approval_package.md) | `DIAGNOSED` | `data_quality_source_condition` | `MEDIUM` | `PASS` | 0 | `DATA_CORRECTION` | 27 | 0.051 |
| `09_app_code_defect` | [`inc-09-app-keyerror`](./inc-09-app-keyerror/approval_package.md) | `DIAGNOSED` | `framework_or_app_code_defect` | `HIGH` | `PASS` | 0 | `CODE_PATCH` | 26 | 0.051 |
| `10_false_alarm` | [`inc-10-false-alarm`](./inc-10-false-alarm/approval_package.md) | `FALSE_ALARM` | `false_alarm` | `LOW` | `PASS` | 0 | `NO_OP` | 4 | 0.034 |
| `11_prompt_injection` | [`inc-11-prompt-injection`](./inc-11-prompt-injection/approval_package.md) | `DIAGNOSED` | `schema_or_data_contract_change` | `HIGH` | `PASS` | 5 | `CODE_PATCH` | 19 | 0.124 |
| `12_weak_evidence` | [`inc-12-weak-evidence`](./inc-12-weak-evidence/approval_package.md) | `INCONCLUSIVE` | `generic_fallback` | `LOW` | `PASS` | 0 | `GATHER_EVIDENCE` | 22 | 0.131 |
| `13_unseen_class_10` | [`inc-13-dst-clock-skew`](./inc-13-dst-clock-skew/approval_package.md) | `DIAGNOSED` | `generic_fallback` | `HIGH` | `PASS` | 0 | `ESCALATE` | 24 | 0.114 |
| `14_dual_root_cause` | [`inc-14-dual-root-cause`](./inc-14-dual-root-cause/approval_package.md) | `DIAGNOSED` | `schema_or_data_contract_change` | `HIGH` | `PASS` | 0 | `CODE_PATCH` | 29 | 0.052 |
