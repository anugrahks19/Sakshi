"""Level 02 Remediation Engine with Fail-Closed Hard Gate, Typed Proposals & Read-Only Validation (v2.2).

Consumes the frozen `Level1Result` from Track A and emits a strictly `NOT_APPLIED`
`RemediationProposal` + `ApprovalPackage` (all 8 FAQ Q60 fields).

Hard Gate Precedence (Aligned with Track A nodes.py):
  1. INCONCLUSIVE (rca_status or confidence_level) -> GATHER_EVIDENCE (takes precedence over is_real_incident=False)
  2. Verifier FAIL or unresolved contradictions (stage1 == FAIL, stage2_entailment == FAIL, contradictions != NONE) -> GATHER_EVIDENCE
  3. FALSE_ALARM (rca_status == FALSE_ALARM or not is_real_incident) -> NO_OP
  4. DIAGNOSED -> Synthesize minimal NOT_APPLIED proposal + run mandatory domain validators
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from sakshi.contracts import (
    ApprovalPackage,
    HumanApprovalGate,
    Level1Result,
    ReadOnlyBrokerProtocol,
    RemediationProposal,
)
from sakshi.remediation.validators import run_all_validators


def _infer_target_component(l1: Level1Result) -> str:
    if l1.where_it_occurred and l1.where_it_occurred.strip():
        return l1.where_it_occurred.strip()
    if l1.affected_components:
        return l1.affected_components[0]
    return "platform:unknown_component"


def _has_verifier_failure(l1: Level1Result) -> Optional[str]:
    reasons: list[str] = []
    if l1.verifier_stage1 == "FAIL":
        reasons.append("verifier_stage1=FAIL")
    if l1.verifier_stage2_entailment == "FAIL":
        reasons.append("verifier_stage2_entailment=FAIL")
    contradictions = (l1.verifier_stage2_contradictions or "").strip()
    if contradictions and contradictions.upper() != "NONE":
        reasons.append(f"verifier_stage2_contradictions={contradictions}")
    return "; ".join(reasons) if reasons else None


def _synthesize_diagnosed_proposal(
    l1: Level1Result,
    broker: Optional[ReadOnlyBrokerProtocol] = None,
) -> RemediationProposal:
    """Build a minimal, grounded, strictly NOT_APPLIED RemediationProposal."""
    fc = l1.failure_class.lower()
    target = _infer_target_component(l1)
    impacted = list(dict.fromkeys(l1.affected_components + l1.downstream_dependencies))
    why = l1.why_it_happened or l1.what_went_wrong or "Verified root cause from Level 1 diagnosis."

    config_hint = ""
    if broker is not None and target.endswith((".yaml", ".yml", ".json", ".sql", ".py")):
        try:
            rel_path = target.split(":", 1)[1] if ":" in target else target
            resp = broker.read_config(rel_path)
            if isinstance(resp, dict) and resp.get("content"):
                config_hint = f" (inspected read-only artifact: {rel_path})"
        except Exception:
            pass

    if "schema" in fc or "contract" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="CODE_PATCH",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Minimal compatibility alias in SQL transform:\n"
                "```sql\n"
                "SELECT\n"
                "    order_id,\n"
                "    customer_id,\n"
                "    substr(order_ts, 1, 10) AS order_date,\n"
                "    gross_amount AS total_amt_usd,\n"
                "    shipping_zone\n"
                "FROM raw_orders\n"
                "WHERE status != 'CANCELLED';\n"
                "```"
            ),
            justification=f"Restores downstream schema compatibility without breaking consumers. Root cause: {why}{config_hint}",
            risks=[
                "Verify gross_amount semantic equivalence with prior total_amt (tax/discount inclusion).",
                "Downstream backfill may be required for skipped partitions.",
            ],
            impacted_components=impacted,
            validation_approach="Run sqlglot AST parse + read-only SQLite EXPLAIN QUERY PLAN and staging row-count/sum parity check.",
            rollback_plan=f"Revert compatibility alias in {target} or coordinate upstream producer rollback.",
        )

    if "sql" in fc or "transform" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="CODE_PATCH",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Guard division by zero using NULLIF:\n"
                "```sql\n"
                "SELECT\n"
                "    order_date,\n"
                "    COUNT(*) AS order_count,\n"
                "    SUM(total_amt_usd) AS gross_revenue_usd,\n"
                "    SUM(total_amt_usd) / NULLIF(COUNT(*), 0) AS avg_order_value_usd\n"
                "FROM stg_orders\n"
                "GROUP BY order_date;\n"
                "```"
            ),
            justification=f"Prevents division-by-zero SQL runtime failures on empty partitions. Root cause: {why}{config_hint}",
            risks=["Returns NULL instead of raising when order_count=0; verify BI null handling."],
            impacted_components=impacted,
            validation_approach="Run sqlglot parse + read-only EXPLAIN QUERY PLAN and unit test on 0-row partition.",
            rollback_plan=f"Revert SQL change in {target} to prior commit.",
        )

    if "auth" in fc or "iam" in fc or "permission" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="PERMISSION_CHANGE",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Rotate expired credential and enforce least-privilege IAM binding:\n"
                "```json\n"
                "{\n"
                '  "service_account": "ingest-sa@demo.iam.gserviceaccount.com",\n'
                '  "bindings": [\n'
                '    {"role": "roles/bigquery.dataViewer", "resource": "dataset:raw_orders"},\n'
                '    {"role": "roles/bigquery.dataEditor", "resource": "dataset:stg_orders"}\n'
                "  ]\n"
                "}\n"
                "```"
            ),
            justification=f"Restores least-privilege access without granting wildcard roles. Root cause: {why}{config_hint}",
            risks=["Credential rotation requires secret-store sync before pipeline retry."],
            impacted_components=impacted,
            validation_approach="Validate IAM policy JSON for least-privilege compliance and run read-only dry-run auth check.",
            rollback_plan="Revoke newly issued token and restore prior IAM binding snapshot.",
        )

    if "infra" in fc or "k8s" in fc or "config" in fc or "gcp" in fc or "cloud" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="CONFIG_CHANGE",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Restore baseline resource/region configuration:\n"
                "```yaml\n"
                "pipeline: orders_transform\n"
                "region: us-central1\n"
                "bigquery_slots: 500\n"
                "timeout_sec: 300\n"
                "batch_size: 1000\n"
                "retry_backoff_sec: 5\n"
                "```"
            ),
            justification=f"Eliminates configuration drift/resource exhaustion identified in Level 1. Root cause: {why}{config_hint}",
            risks=["Verify cluster/quota capacity in us-central1 before applying."],
            impacted_components=impacted,
            validation_approach="Run YAML schema lint + dry-run config diff against last known-good commit.",
            rollback_plan=f"Revert {target} to previous Git revision.",
        )

    if "api" in fc or "rate_limit" in fc or "dependency" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="WAIT",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Respect upstream Retry-After window (WAIT) and enable jittered "
                "exponential backoff (retry_backoff_sec >= 5) before replaying failed requests."
            ),
            justification=f"External dependency is rate-limiting (HTTP 429); immediate retries amplify failure. Root cause: {why}",
            risks=["Short-term ingestion delay while upstream rate-limit window resets."],
            impacted_components=impacted,
            validation_approach="Monitor upstream 429 rate returning <1% before resuming batch replay.",
            rollback_plan="Disable backoff override if upstream confirms quota increase.",
        )

    if "app" in fc or "code" in fc or "framework" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="CODE_PATCH",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Defensive key lookup with safe fallback:\n"
                "```python\n"
                "def normalize_order_payload(payload: dict) -> dict:\n"
                '    zone = payload.get("shipping_zone", "UNKNOWN")\n'
                "    return {\n"
                '        "order_id": payload["order_id"],\n'
                '        "total_amt": float(payload["total_amt"]),\n'
                '        "shipping_zone": zone,\n'
                "    }\n"
                "```"
            ),
            justification=f"Prevents unhandled KeyError crash on payloads omitting optional fields. Root cause: {why}{config_hint}",
            risks=["Orders missing shipping_zone will map to 'UNKNOWN'; confirm downstream analytics filter."],
            impacted_components=impacted,
            validation_approach="Run Python ast.parse syntax check + unit tests covering missing shipping_zone.",
            rollback_plan=f"Revert patch in {target} via standard Git revert PR.",
        )

    if "data_quality" in fc or "source" in fc:
        return RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="DATA_CORRECTION",
            target_component=target,
            proposed_change=(
                "PROPOSED (NOT APPLIED) — Quarantine anomalous partition rows (null customer_id / duplicates) "
                "into dead-letter table and notify upstream partner feed owner before re-running downstream aggregation."
            ),
            justification=f"Prevents silent data corruption from propagating into executive dashboards. Root cause: {why}",
            risks=["Delayed dashboard freshness until upstream partner corrects guest-checkout feed."],
            impacted_components=impacted,
            validation_approach="Run read-only SQL null-rate and duplicate-key count verification on staging snapshot.",
            rollback_plan="Restore quarantined partition records from immutable raw archive if partner confirms valid schema.",
        )

    return RemediationProposal(
        applied=False,
        status="NOT_APPLIED",
        action_type="ESCALATE",
        target_component=target,
        proposed_change=(
            f"PROPOSED (NOT APPLIED) — Escalate to domain on-call with verified causal chain for '{l1.failure_class}': "
            f"{why}. Coordinate targeted fix after verifying upstream/downstream blast radius."
        ),
        justification=f"Novel or compound failure class ({l1.failure_class}) warrants human-reviewed remediation plan.",
        risks=["Unverified automated config changes on unseen failure classes risk widening blast radius."],
        impacted_components=impacted,
        validation_approach="Confirm anomaly metrics return to 24h baseline in staging before production rollout.",
        rollback_plan="No automated mutation proposed; maintain current read-only baseline until engineer sign-off.",
    )


def generate_remediation(
    l1: Level1Result,
    broker: Optional[ReadOnlyBrokerProtocol] = None,
    platform_dir: Optional[Path] = None,
) -> RemediationProposal:
    """Level 02 Fail-Closed Hard Gate + Remediation Synthesis + Multi-Domain Read-Only Validation."""
    verifier_fail = _has_verifier_failure(l1)

    # 1. INCONCLUSIVE takes strict precedence over is_real_incident=False (Finding #11)
    if l1.rca_status == "INCONCLUSIVE" or l1.confidence_level == "INCONCLUSIVE":
        missing = "; ".join(l1.missing_evidence_and_limitations) or "Missing corroborating logs/metrics."
        proposal = RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="GATHER_EVIDENCE",
            target_component=_infer_target_component(l1),
            proposed_change=f"GATHER ADDITIONAL READ-ONLY EVIDENCE — Missing: {missing}",
            justification="Level 02 Hard Gate blocks mutating remediation when Level 1 diagnosis is INCONCLUSIVE.",
            risks=["Applying a fix without confirmed root cause risks masking or worsening the real fault."],
            impacted_components=list(l1.affected_components),
            validation_approach="Collect missing telemetry and use 'Request More Investigation' in the HITL gate.",
            rollback_plan="Not applicable (GATHER_EVIDENCE).",
        )
    # 2. Failed Level 1 verification or unresolved contradictions block mutating proposals (Finding #4)
    elif verifier_fail is not None and l1.rca_status != "FALSE_ALARM":
        proposal = RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="GATHER_EVIDENCE",
            target_component=_infer_target_component(l1),
            proposed_change=(
                f"GATHER ADDITIONAL READ-ONLY EVIDENCE — Level 1 verification failed ({verifier_fail}). "
                "Mutating remediation suppressed until evidence grounding passes."
            ),
            justification=f"Level 02 Hard Gate blocks mutating proposals when Level 1 verifiers fail ({verifier_fail}).",
            risks=["Unverified claims or unresolved contradictions could target the wrong component."],
            impacted_components=list(l1.affected_components),
            validation_approach="Trigger 'Request More Investigation' to re-ground claims against verified telemetry.",
            rollback_plan="Not applicable (GATHER_EVIDENCE).",
        )
    # 3. Corroborated FALSE_ALARM -> NO_OP
    elif l1.rca_status == "FALSE_ALARM" or not l1.is_real_incident:
        proposal = RemediationProposal(
            applied=False,
            status="NOT_APPLIED",
            action_type="NO_OP",
            target_component=_infer_target_component(l1),
            proposed_change="NO ACTION REQUIRED — Corroborated false alarm; metrics and pipeline health are nominal.",
            justification="Level 02 Hard Gate suppresses mutating remediations on corroborated false alarms.",
            risks=["None (no system change proposed)."],
            impacted_components=list(l1.affected_components),
            validation_approach="Continue passive monitoring; optionally tune alert threshold to reduce future noise.",
            rollback_plan="Not applicable (NO_OP).",
        )
    # 4. Verified DIAGNOSED -> Synthesize minimal NOT_APPLIED proposal
    else:
        proposal = _synthesize_diagnosed_proposal(l1, broker=broker)

    validator_results, overall_safety = run_all_validators(proposal, l1, platform_dir=platform_dir)
    proposal.validator_results = validator_results
    proposal.safety_linter = "PASS" if overall_safety == "PASS" else "FAIL"
    return proposal


def build_approval_package(
    l1: Level1Result,
    broker: Optional[ReadOnlyBrokerProtocol] = None,
    platform_dir: Optional[Path] = None,
    include_level2: bool = True,
) -> ApprovalPackage:
    """Assemble the unified Level 01 + Level 02 ApprovalPackage."""
    remediation = (
        generate_remediation(l1, broker=broker, platform_dir=platform_dir)
        if include_level2
        else None
    )
    return ApprovalPackage(
        level1=l1,
        remediation_recommendation=remediation,
        human_approval_gate=HumanApprovalGate(
            status="PENDING",
            allowed_actions=["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"],
            auto_execute_on_approve=False,
        ),
    )
