"""Dual machine-readable (JSON) and one-screen human-readable (Markdown) Approval Package exporter.

Satisfies FAQ Q59 (12 Level 1 fields), Q60 (8 Level 2 fields), Q62 (dual JSON + human-readable),
and Problem Statement p. 3 (one-screen summary first, expandable detail with evidence links).
"""

from __future__ import annotations

from pathlib import Path

from sakshi.contracts import ApprovalPackage


def render_approval_markdown(package: ApprovalPackage) -> str:
    """Render a deterministic, one-screen-first human-readable approval package."""
    l1 = package.level1
    rem = package.remediation_recommendation
    gate = package.human_approval_gate

    lines: list[str] = [
        f"# Sakshi Incident Approval Package — `{l1.incident_id}`",
        "",
        f"> **Status:** `{l1.rca_status}` | **Severity:** `{l1.severity}` | "
        f"**Confidence:** `{l1.confidence_level}` ({l1.confidence_score:.2f}) | "
        f"**HITL Gate:** `{gate.status}` | **Execution:** `READ-ONLY / NOT_APPLIED`",
        "",
    ]

    # Judge Hooks Banner
    badges: list[str] = []
    if l1.injection_flags_detected > 0:
        badges.append(f"**[ALERT] Telemetry Injection Blocked:** `{l1.injection_flags_detected}` suspicious instruction(s) flagged in trace")
    if l1.security_violations_blocked > 0:
        badges.append(f"**[SECURITY] Write Violations Blocked:** `{l1.security_violations_blocked}`")
    badges.append(f"**Hallucination Interception:** Stripped `{l1.unverified_claims_stripped}` unverified claim(s) -> re-grounded")
    lines.append(" | ".join(badges))
    lines.append("")

    # One-Screen Above-the-Fold Summary
    lines.extend(
        [
            "## One-Screen Summary",
            f"- **What Went Wrong:** {l1.what_went_wrong}",
            f"- **Where It Occurred:** `{l1.where_it_occurred}`",
            f"- **Why It Happened:** {l1.why_it_happened}",
            f"- **Classification:** `{'REAL INCIDENT' if l1.is_real_incident else 'FALSE ALARM'}` (`{l1.failure_class}`) — {l1.severity_justification}",
            f"- **Causal Chain:** {' -> '.join(l1.causal_chain) if l1.causal_chain else 'N/A'}",
            f"- **Verifiers:** Stage 1 `{l1.verifier_stage1}` | Stage 2 Entailment `{l1.verifier_stage2_entailment}` | Contradictions `{l1.verifier_stage2_contradictions}`",
            "",
        ]
    )

    # Judge Hook 1: Why NOT B? Falsification Receipt
    if l1.falsification_receipt:
        fr = l1.falsification_receipt
        lines.extend(
            [
                "### Why NOT B? (Falsification Receipt)",
                f"- **Runner-Up Hypothesis Ruled Out:** {fr.runner_up_hypothesis}",
                f"- **Disproving Metric:** `{fr.disproving_metric}` (Evidence: `{fr.disproving_evidence_id}`)",
                f"- **Evidence Bundle SHA-256:** `{fr.evidence_bundle_sha256}`",
                "",
            ]
        )

    # Level 02 Remediation Section
    if rem is not None:
        val_summary = ", ".join(
            f"{name}={info.get('status', 'UNKNOWN')}" for name, info in rem.validator_results.items()
        ) or "NONE"
        lines.extend(
            [
                "## Proposed Remediation (`NOT_APPLIED` — Advisory Only)",
                f"- **Action Type:** `{rem.action_type}` | **Target:** `{rem.target_component}` | **Safety Linter:** `{rem.safety_linter}`",
                f"- **Validators:** `{val_summary}`",
                f"- **Justification:** {rem.justification}",
                "",
                "### Proposed Change (NOT APPLIED)",
                rem.proposed_change,
                "",
                f"- **Risks:** {'; '.join(rem.risks) if rem.risks else 'None listed'}",
                f"- **Impacted Components:** {', '.join(rem.impacted_components) if rem.impacted_components else 'None'}",
                f"- **Validation Approach:** {rem.validation_approach}",
                f"- **Rollback Plan:** {rem.rollback_plan}",
                "",
            ]
        )

    # Hard HITL Gate Section
    lines.extend(
        [
            "## Human Approval Gate (Mandatory Boundary)",
            f"- **Gate Status:** `{gate.status}` (`auto_execute_on_approve={gate.auto_execute_on_approve}`)",
            f"- **Allowed Actions:** {', '.join(gate.allowed_actions)}",
        ]
    )
    if gate.operator_note:
        lines.append(f"- **Operator Note:** {gate.operator_note}")
    if gate.audit_receipt_sha256:
        lines.append(f"- **Audit Receipt SHA-256:** `{gate.audit_receipt_sha256}`")
    lines.append("")

    # Expandable Technical Details
    lines.extend(["<details>", "<summary><strong>Expandable Details: Timeline, Hypotheses, Evidence Ledger & Missing Evidence</strong></summary>", ""])

    lines.append("### Incident Timeline")
    if l1.incident_timeline:
        for ev in l1.incident_timeline:
            ts = ev.get("utc_ts", "unknown")
            desc = ev.get("event", ev.get("summary", ""))
            eid = ev.get("evidence_id", "")
            lines.append(f"- `{ts}` — {desc} (`{eid}`)")
    else:
        lines.append("- No timeline events recorded.")
    lines.append("")

    lines.append("### Evaluated Hypotheses")
    if l1.evaluated_hypotheses:
        for h in l1.evaluated_hypotheses:
            lines.append(f"- **{h.id}** [`{h.status}` | score={h.score:.2f}]: {h.statement} (evidence: `{', '.join(h.evidence_ids)}`)")
    else:
        lines.append("- No hypotheses recorded.")
    lines.append("")

    lines.append("### Confirmed Findings vs. Assumptions vs. Missing Evidence")
    for cf in l1.confirmed_findings:
        lines.append(f"- **[CONFIRMED]** {cf.claim} (citations: `{', '.join(cf.evidence_ids)}`)")
    for a in l1.assumptions_and_hypotheses:
        lines.append(f"- **[ASSUMPTION]** {a}")
    for m in l1.missing_evidence_and_limitations:
        lines.append(f"- **[MISSING / LIMITATION]** {m}")
    lines.append("")

    lines.append("### Retrieved Evidence References")
    for ref in l1.evidence_references:
        lines.append(
            f"- `{ref.evidence_id}` (`{ref.span_id}` | `{ref.source}` | `{ref.utc_ts}` | sha256=`{ref.sha256[:12]}`): {ref.summary}"
        )
    lines.extend(["", "</details>", ""])

    return "\n".join(lines)


def export_approval_package(package: ApprovalPackage, output_dir: Path) -> tuple[Path, Path]:
    """Write canonical `approval_package.json` and `approval_package.md` into `output_dir/<incident_id>/`."""
    inc_dir = Path(output_dir) / package.level1.incident_id
    inc_dir.mkdir(parents=True, exist_ok=True)

    json_path = inc_dir / "approval_package.json"
    md_path = inc_dir / "approval_package.md"

    json_path.write_text(package.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_approval_markdown(package), encoding="utf-8")
    return json_path, md_path
