"""Deterministic Blueprint-First nodes for Level 1 Investigation & Diagnosis.

Implements:
- Post-triage metric-corroborated False Alarm invariant (never hijacked by untrusted logs)
- Top-2 Composable YAML Playbook routing (< 0.70 -> 00_generic_fallback.yaml)
- Multi-root-cause set scoring (margin computed strictly against REJECTED hypotheses)
- "Why NOT B?" Falsification Receipt with SHA-256 evidence bundle hash
- Stage 1 (normalized + AST math) & Stage 2 (batched entailment + contradiction) verification
- Tripartite Epistemic Output (confirmed_findings / assumptions / missing_evidence)
"""

from __future__ import annotations

import json
import re
from typing import Any

from playbooks.schema import PlaybookRegistry, PlaybookSpec
from sakshi.config import SakshiConfig
from sakshi.contracts import (
    ClaimWithEvidence,
    FalsificationReceipt,
    Hypothesis,
    Level1Result,
)
from sakshi.graph.state import WorkflowState
from sakshi.ledger.evidence_ledger import EvidenceLedger
from sakshi.ledger.trace_logger import TraceLogger
from sakshi.ledger.usage_tracker import UsageTracker
from sakshi.llm.client import LLMClient, SYSTEM_DIAGNOSE_PROMPT
from sakshi.security.injection_firewall import InjectionFirewall
from sakshi.security.ro_broker import ReadOnlyBroker
from sakshi.verifier.stage1_deterministic import verify_stage1
from sakshi.verifier.stage2_entailment import verify_stage2

_ERROR_KEYWORDS = (
    "error", "fail", "exception", "timeout", "denied", "401", "403", "429", "500", "503",
    "oom", "column", "null", "missing", "skew", "negative", "empty", "retry",
)
_BENIGN_PHRASES = ("0 errors", "no errors", "0 error", "healthcheck ok", "returned to baseline")


def _extract_error_logs(ledger: EvidenceLedger) -> list[tuple[str, dict[str, Any]]]:
    hits: list[tuple[str, dict[str, Any]]] = []
    for entry in ledger.all_entries():
        if entry.ref.source != "query_logs":
            continue
        logs = entry.redacted_obj.get("logs", []) if isinstance(entry.redacted_obj, dict) else []
        for row in logs:
            level = str(row.get("level", "")).upper()
            msg = str(row.get("message", row.get("msg", "")))
            msg_low = msg.lower()
            if level in ("ERROR", "CRITICAL", "FATAL"):
                hits.append((entry.ref.evidence_id, row))
            elif level == "WARN" and any(k in msg_low for k in _ERROR_KEYWORDS):
                hits.append((entry.ref.evidence_id, row))
            elif level not in ("INFO", "DEBUG") and any(k in msg_low for k in _ERROR_KEYWORDS) and not any(b in msg_low for b in _BENIGN_PHRASES):
                hits.append((entry.ref.evidence_id, row))
    return hits


def _extract_failed_pipelines(ledger: EvidenceLedger) -> list[tuple[str, dict[str, Any]]]:
    hits: list[tuple[str, dict[str, Any]]] = []
    for entry in ledger.all_entries():
        if entry.ref.source != "get_pipeline_runs":
            continue
        runs = entry.redacted_obj.get("runs", []) if isinstance(entry.redacted_obj, dict) else []
        for run in runs:
            st = str(run.get("status", run.get("state", ""))).upper()
            if st in ("FAILED", "ERROR", "UPSTREAM_FAILED", "CRASHED"):
                hits.append((entry.ref.evidence_id, run))
    return hits


def _extract_anomalous_metrics(ledger: EvidenceLedger) -> tuple[list[tuple[str, dict[str, Any]]], list[tuple[str, dict[str, Any]]]]:
    """Separate anomalous post-onset metrics from healthy baseline-matching metrics (long & wide format)."""
    anomalous: list[tuple[str, dict[str, Any]]] = []
    healthy: list[tuple[str, dict[str, Any]]] = []
    wide_substr_thresholds: list[tuple[str, float]] = [
        ("error_rate", 0.05),
        ("memory_util", 90.0),
        ("cpu_util", 95.0),
        ("freshness_lag", 1800.0),
        ("latency_p95", 5000.0),
        ("null_rate", 0.10),
        ("null_pct", 10.0),
        ("duplicate", 0.05),
        ("clock_skew", 60.0),
        ("negative_", 1.0),
        ("429", 0.05),
        ("5xx", 0.05),
        ("oom", 1.0),
    ]
    for entry in ledger.all_entries():
        if entry.ref.source != "query_metrics":
            continue
        pts = entry.redacted_obj.get("metrics", []) if isinstance(entry.redacted_obj, dict) else []
        for pt in pts:
            val = pt.get("value")
            base = pt.get("baseline")
            status = str(pt.get("status", "")).upper()
            try:
                f_val = float(val) if val is not None else None
                f_base = float(base) if base is not None else None
            except (ValueError, TypeError):
                f_val, f_base = None, None
            is_wide_anom = False
            for k, v in pt.items():
                if v is None or k in ("utc_ts", "timestamp", "component", "service", "status"):
                    continue
                k_low = str(k).lower()
                for sub, thresh in wide_substr_thresholds:
                    if sub in k_low:
                        try:
                            if float(v) >= thresh:
                                is_wide_anom = True
                                break
                        except (ValueError, TypeError):
                            pass
                if is_wide_anom:
                    break
            if status in ("ANOMALY", "BREACH", "CRITICAL", "DEGRADED") or is_wide_anom:
                anomalous.append((entry.ref.evidence_id, pt))
            elif f_val is not None and f_base is not None and f_base > 0 and abs(f_val - f_base) / f_base >= 0.5:
                anomalous.append((entry.ref.evidence_id, pt))
            else:
                healthy.append((entry.ref.evidence_id, pt))
    return anomalous, healthy


def _extract_git_changes(ledger: EvidenceLedger) -> list[tuple[str, dict[str, Any]]]:
    hits: list[tuple[str, dict[str, Any]]] = []
    for entry in ledger.all_entries():
        if entry.ref.source != "git_log_diff":
            continue
        obj = entry.redacted_obj if isinstance(entry.redacted_obj, dict) else {}
        commits = obj.get("commits", [])
        if commits:
            for c in commits:
                hits.append((entry.ref.evidence_id, c))
        elif obj.get("output"):
            hits.append((entry.ref.evidence_id, {"diff": obj["output"][:400]}))
    return hits


def node_triage(
    state: WorkflowState,
    broker: ReadOnlyBroker,
    ledger: EvidenceLedger,
    trace: TraceLogger,
) -> None:
    """Bounded initial triage pass: dependency graph, metrics, pipeline runs, and recent logs."""
    comp = state.primary_component
    ledger.advance_turn()

    g_res = broker.get_dependency_graph(comp)
    g_data = g_res["data"]
    state.upstream_dependencies = list(g_data.get("upstream", []))
    state.downstream_dependencies = list(g_data.get("downstream", []))
    state.affected_components = list(dict.fromkeys([comp, *state.downstream_dependencies]))
    state.tools_executed.append("get_dependency_graph")

    # Query component metrics/logs; if bundle carries multi-service telemetry, also capture "*"
    m_res = broker.query_metrics(comp)
    if m_res["data"].get("count", 0) == 0 and broker.bundle_data.get("metrics"):
        broker.query_metrics("*")
    state.tools_executed.append("query_metrics")

    broker.get_pipeline_runs(comp if comp != "unknown_component" else None)
    state.tools_executed.append("get_pipeline_runs")

    l_res = broker.query_logs(comp if comp != "unknown_component" else "*")
    if l_res["data"].get("count", 0) == 0 and broker.bundle_data.get("logs"):
        broker.query_logs("*")
    state.tools_executed.append("query_logs")

    trace.log(
        phase="TRIAGE",
        action="initial_bounded_triage_complete",
        evidence_ids=[r.evidence_id for r in ledger.all_refs()[-4:]],
        rationale=f"Triage complete for '{comp}': {len(state.upstream_dependencies)} upstream, {len(state.downstream_dependencies)} downstream.",
    )


def node_detect(
    state: WorkflowState,
    ledger: EvidenceLedger,
    trace: TraceLogger,
) -> None:
    """Post-triage Real vs. False Alarm gate with metric/pipeline corroboration invariant."""
    err_logs = _extract_error_logs(ledger)
    failed_pipes = _extract_failed_pipelines(ledger)
    anom_metrics, healthy_metrics = _extract_anomalous_metrics(ledger)

    # Check if we actually retrieved healthy metrics directly corroborating the alerted component
    comp_base = state.primary_component.split(":", 1)[-1].lower()
    corroborating_healthy = [
        (eid, pt)
        for eid, pt in healthy_metrics
        if comp_base in str(pt.get("component", pt.get("service", ""))).lower()
    ]

    # Hard invariant: FALSE_ALARM requires ZERO failed pipelines, ZERO error logs,
    # ZERO anomalous metrics, AND positive corroborating healthy telemetry for the alerted component.
    if not failed_pipes and not err_logs and not anom_metrics and corroborating_healthy:
        state.is_real_incident = False
        state.severity = "NONE"
        state.false_alarm_evidence_refs = list(dict.fromkeys(eid for eid, _ in corroborating_healthy))
        state.severity_justification = (
            f"Corroborated false alarm: {len(corroborating_healthy)} metric checks within baseline, "
            "0 failed pipeline runs, 0 error logs."
        )
    else:
        state.is_real_incident = True
        blast = len(state.downstream_dependencies)
        if blast >= 3 or len(failed_pipes) >= 2:
            state.severity = "SEV1"
        elif blast >= 1 or failed_pipes or anom_metrics:
            state.severity = "SEV2"
        elif err_logs:
            state.severity = "SEV3"
        else:
            state.severity = "SEV4"
        state.severity_justification = (
            f"Real incident: {len(failed_pipes)} failed pipeline runs, {len(err_logs)} error logs, "
            f"{len(anom_metrics)} anomalous metrics, {blast} downstream components in blast radius."
        )

    trace.log(
        phase="DETECT",
        action="real_vs_false_alarm_gate",
        evidence_ids=state.false_alarm_evidence_refs or [r.evidence_id for r in ledger.all_refs()[:3]],
        rationale=state.severity_justification,
    )


def node_route(
    state: WorkflowState,
    registry: PlaybookRegistry,
    ledger: EvidenceLedger,
    trace: TraceLogger,
    config: SakshiConfig,
) -> list[PlaybookSpec]:
    """Top-2 Composable Playbook Router; falls back to 00_generic_fallback.yaml when conf < 0.70."""
    corpus_parts = [json.dumps(state.initial_signal, default=str)]
    for entry in ledger.all_entries():
        if entry.ref.source in ("query_logs", "get_pipeline_runs", "inspect_schema_dq"):
            corpus_parts.append(entry.redacted_text[:1000])
    if state.operator_notes:
        corpus_parts.extend(state.operator_notes)

    selected, top_conf = registry.route_top_k(
        "\n".join(corpus_parts), k=2, min_confidence=config.playbook_confidence_threshold
    )
    state.failure_class = selected[0].class_id
    state.playbooks_used = [pb.file_name for pb in selected]
    state.playbook_confidence = top_conf

    # Initialize competing hypotheses from selected playbooks (unless already resumed)
    if not state.hypotheses:
        h_idx = 1
        for pb in selected:
            for dim in pb.hypothesis_dimensions[:2]:
                state.hypotheses.append(
                    Hypothesis(id=f"H{h_idx}", statement=dim, failure_class=pb.class_id, status="OPEN")
                )
                h_idx += 1

    trace.log(
        phase="ROUTE",
        action="composable_playbook_route",
        hypotheses_snapshot=[h.model_dump() for h in state.hypotheses],
        rationale=f"Routed to {state.playbooks_used} (primary={state.failure_class}, conf={top_conf}).",
    )
    return selected


def node_investigate(
    state: WorkflowState,
    playbooks: list[PlaybookSpec],
    broker: ReadOnlyBroker,
    ledger: EvidenceLedger,
    trace: TraceLogger,
    include_past_incidents: bool = False,
) -> None:
    """Execute playbook read-only tools + upstream walk; defer search_past_incidents until after core pass."""
    ledger.advance_turn()
    comp = state.primary_component
    desired_tools: list[str] = []
    for pb in playbooks:
        for t in pb.default_tools:
            if t not in desired_tools:
                desired_tools.append(t)

    for tool_name in desired_tools:
        if tool_name == "search_past_incidents" and not include_past_incidents:
            continue
        if tool_name in state.tools_executed and state.loop_backs_executed == 0:
            continue
        if tool_name == "git_log_diff":
            broker.git_log_diff()
        elif tool_name == "inspect_schema_dq":
            broker.inspect_schema_dq(comp)
        elif tool_name == "read_config":
            broker.read_config(f"configs/{comp}.yaml")
        elif tool_name == "check_cloud_status":
            broker.check_cloud_status()
        elif tool_name == "query_logs":
            target = state.upstream_dependencies[0] if state.upstream_dependencies else "*"
            broker.query_logs(target)
        elif tool_name == "query_metrics":
            target = state.upstream_dependencies[0] if state.upstream_dependencies else comp
            broker.query_metrics(target)
        elif tool_name == "get_pipeline_runs":
            broker.get_pipeline_runs(None)
        elif tool_name == "get_dependency_graph":
            if state.upstream_dependencies:
                broker.get_dependency_graph(state.upstream_dependencies[0])
        if tool_name not in state.tools_executed:
            state.tools_executed.append(tool_name)

    if include_past_incidents and "search_past_incidents" not in state.tools_executed:
        broker.search_past_incidents(f"{state.failure_class} {comp}")
        state.tools_executed.append("search_past_incidents")

    trace.log(
        phase="INVESTIGATE",
        action="bounded_investigation_pass",
        evidence_ids=[r.evidence_id for r in ledger.all_refs()[-3:]],
        rationale=f"Executed tools: {state.tools_executed} (loop={state.loop_backs_executed}).",
    )


def evaluate_evidence_sufficiency(
    state: WorkflowState,
    playbooks: list[PlaybookSpec],
    ledger: EvidenceLedger,
) -> tuple[bool, list[str]]:
    """Check whether required corroboration modalities from selected playbooks have non-empty evidence."""
    source_to_mod = {
        "query_logs": "logs",
        "query_metrics": "metrics",
        "get_pipeline_runs": "pipeline_runs",
        "git_log_diff": "git",
        "inspect_schema_dq": "schema",
        "read_config": "config",
        "check_cloud_status": "cloud_status",
        "get_dependency_graph": "graph",
    }
    covered: set[str] = set()
    for entry in ledger.all_entries():
        mod = source_to_mod.get(entry.ref.source)
        if not mod:
            continue
        obj = entry.redacted_obj
        if isinstance(obj, dict):
            non_empty = any(
                bool(v)
                for k, v in obj.items()
                if k not in ("service", "component", "pipeline", "table", "ref", "path", "count", "exists", "note")
            )
            if non_empty:
                covered.add(mod)

    required = set()
    for pb in playbooks:
        required.update(pb.required_corroboration_modalities)

    missing = sorted(required - covered)
    return len(missing) == 0, missing


def _score_hypotheses_and_build_claims(
    state: WorkflowState,
    ledger: EvidenceLedger,
) -> tuple[list[ClaimWithEvidence], list[str], list[dict[str, Any]], FalsificationReceipt | None]:
    """Deterministically score competing hypotheses (supporting multi-root-cause sets) and emit grounded claims."""
    err_logs = _extract_error_logs(ledger)
    failed_pipes = _extract_failed_pipelines(ledger)
    anom_metrics, healthy_metrics = _extract_anomalous_metrics(ledger)
    git_changes = _extract_git_changes(ledger)

    claims: list[ClaimWithEvidence] = []
    timeline: list[dict[str, Any]] = []
    root_causes: list[str] = []

    # Build chronological timeline from verified ledger entries
    for eid, c in git_changes[:2]:
        ts = str(c.get("utc_ts", c.get("timestamp", "")))
        sha = str(c.get("sha", ""))[:7]
        msg = str(c.get("message", c.get("title", "Recent code/config change")))[:120]
        event_txt = f"Git commit {sha}: {msg}".strip() if sha else msg
        timeline.append({"utc_ts": ts, "event": event_txt, "evidence_id": eid})
        claims.append(ClaimWithEvidence(claim=event_txt, evidence_ids=[eid]))

    for eid, run in failed_pipes[:2]:
        ts = str(run.get("started_at", run.get("utc_ts", "")))
        pname = str(run.get("pipeline_name", run.get("pipeline", run.get("dag_id", "pipeline"))))
        err = str(run.get("error", run.get("status", "FAILED")))[:120]
        event_txt = f"Pipeline {pname} failed: {err}"
        timeline.append({"utc_ts": ts, "event": event_txt, "evidence_id": eid})
        claims.append(ClaimWithEvidence(claim=event_txt, evidence_ids=[eid]))

    for eid, log in err_logs[:3]:
        ts = str(log.get("utc_ts", log.get("timestamp", "")))
        svc = str(log.get("service", state.primary_component))
        msg = str(log.get("message", log.get("msg", "")))[:140]
        event_txt = f"Log error on {svc}: {msg}"
        timeline.append({"utc_ts": ts, "event": event_txt, "evidence_id": eid})
        claims.append(ClaimWithEvidence(claim=event_txt, evidence_ids=[eid]))

    for eid, pt in anom_metrics[:2]:
        ts = str(pt.get("utc_ts", pt.get("timestamp", "")))
        mname = str(pt.get("metric", pt.get("name", "metric")))
        val = pt.get("value")
        base = pt.get("baseline")
        formula = None
        derived = None
        if isinstance(val, (int, float)) and isinstance(base, (int, float)) and base != 0:
            formula = f"({val} - {base}) / {base} * 100"
            derived = round((val - base) / base * 100.0, 3)
            event_txt = f"Metric {mname} deviated from baseline {base} to {val} ({derived:+.1f}%)"
        else:
            event_txt = f"Metric {mname} anomalous at value {val}"
        timeline.append({"utc_ts": ts, "event": event_txt, "evidence_id": eid})
        claims.append(
            ClaimWithEvidence(
                claim=event_txt,
                evidence_ids=[eid],
                formula=formula,
                raw_value=float(val) if isinstance(val, (int, float)) else None,
                derived_value=derived,
            )
        )

    timeline.sort(key=lambda item: str(item.get("utc_ts", "")))

    # Score hypotheses against retrieved evidence (supports concurrent multi-root-cause sets)
    all_text = " ".join(c.claim.lower() for c in claims)
    evidence_ids_all = list(dict.fromkeys(eid for c in claims for eid in c.evidence_ids))

    for hyp in state.hypotheses:
        h_words = {w for w in re.findall(r"[a-z]{4,}", hyp.statement.lower())}
        overlap = sum(1 for w in h_words if w in all_text)
        if overlap >= 2 or (git_changes and "commit" in hyp.statement.lower()) or (failed_pipes and "pipeline" in hyp.statement.lower()):
            hyp.status = "CONFIRMED"
            hyp.score = min(0.95, 0.55 + 0.1 * overlap)
            hyp.evidence_ids = evidence_ids_all[:3]
            root_causes.append(hyp.statement)
        elif healthy_metrics and any(k in hyp.statement.lower() for k in ("resource", "oom", "saturation", "timeout")):
            hyp.status = "REJECTED"
            hyp.score = 0.10
            h_eid, h_pt = healthy_metrics[0]
            hyp.disproving_evidence_id = h_eid
            hyp.disproving_metric = f"{h_pt.get('metric', 'metric')}={h_pt.get('value')} (baseline={h_pt.get('baseline', 'normal')})"
            hyp.evidence_ids = [h_eid]
        else:
            hyp.status = "REJECTED" if evidence_ids_all else "INCONCLUSIVE"
            hyp.score = 0.20
            if evidence_ids_all:
                hyp.disproving_evidence_id = evidence_ids_all[0]
                hyp.disproving_metric = f"No corroborating telemetry found across {len(evidence_ids_all)} retrieved spans"

    # Build "Why NOT B?" Falsification Receipt from top rejected hypothesis
    rejected = [h for h in state.hypotheses if h.status == "REJECTED" and h.disproving_evidence_id]
    receipt: FalsificationReceipt | None = None
    if rejected:
        runner_up = sorted(rejected, key=lambda h: h.score, reverse=True)[0]
        receipt = FalsificationReceipt(
            runner_up_hypothesis=runner_up.statement,
            disproving_evidence_id=runner_up.disproving_evidence_id or "",
            disproving_metric=runner_up.disproving_metric or "Disproved by baseline telemetry",
            evidence_bundle_sha256=ledger.bundle_sha256(),
        )

    if not root_causes and claims:
        root_causes.append(claims[0].claim)

    return claims, root_causes, timeline, receipt


def node_diagnose_and_verify(
    state: WorkflowState,
    playbooks: list[PlaybookSpec],
    ledger: EvidenceLedger,
    firewall: InjectionFirewall,
    broker: ReadOnlyBroker,
    llm: LLMClient,
    tracker: UsageTracker,
    trace: TraceLogger,
    missing_modalities: list[str],
    trace_file: str,
    usage_file: str,
    state_file: str,
) -> Level1Result:
    """Synthesize grounded RCA, run Stage 1 & Stage 2 verifiers, and compute calibrated confidence."""
    if not state.is_real_incident:
        # Full Q59/Q47 false-alarm artifact (never silently dropped)
        claims = [
            ClaimWithEvidence(
                claim=state.severity_justification,
                evidence_ids=state.false_alarm_evidence_refs[:3] or [state.initial_signal_ev_id],
            )
        ]
        s1 = verify_stage1(claims, ledger)
        s2 = verify_stage2(s1.verified_claims, [], False, ledger)
        trace.log(
            phase="DIAGNOSE",
            action="emit_corroborated_false_alarm",
            evidence_ids=state.false_alarm_evidence_refs,
            rationale=state.severity_justification,
        )
        return Level1Result(
            incident_id=state.incident_id,
            summary=f"False alarm on {state.primary_component}: metrics within baseline and zero active failures.",
            initial_abnormal_signal=state.initial_signal,
            is_real_incident=False,
            false_alarm_evidence_refs=state.false_alarm_evidence_refs,
            failure_class="false_alarm",
            playbooks_used=[],
            severity="NONE",
            severity_justification=state.severity_justification,
            affected_components=[],
            upstream_dependencies=state.upstream_dependencies,
            downstream_dependencies=state.downstream_dependencies,
            incident_timeline=[],
            evaluated_hypotheses=state.hypotheses,
            falsification_receipt=None,
            rca_status="FALSE_ALARM",
            root_causes=[],
            what_went_wrong="No active production incident detected (transient or false alert).",
            where_it_occurred=state.primary_component,
            why_it_happened=state.severity_justification,
            causal_chain=[],
            confirmed_findings=s1.verified_claims,
            assumptions_and_hypotheses=s1.demoted_assumptions,
            missing_evidence_and_limitations=[],
            confidence_level="HIGH" if s2.entailment_status == "PASS" else "LOW",
            confidence_score=0.92 if s2.entailment_status == "PASS" else 0.35,
            verifier_stage1=s1.status,
            verifier_stage2_entailment=s2.entailment_status,
            verifier_stage2_contradictions=s2.contradictions_summary,
            unverified_claims_stripped=s1.unverified_claims_stripped,
            evidence_references=ledger.all_refs(),
            loop_backs_executed=state.loop_backs_executed,
            injection_flags_detected=firewall.total_flags_detected,
            security_violations_blocked=broker.security_violations_blocked,
            trace_file=trace_file,
            usage_file=usage_file,
            state_file=state_file,
        )

    # Bounded LLM synthesis call (with Spotlight-delimited context window) if budget allows
    claims, root_causes, timeline, receipt = _score_hypotheses_and_build_claims(state, ledger)
    cited_ids = {eid for c in claims for eid in c.evidence_ids}
    if not state.budget_tripped:
        try:
            ctx = ledger.render_context_window(cited_ids=cited_ids)
            wrapped = firewall.wrap_untrusted_view("CONTEXT_WINDOW", ctx[:6000])
            llm.complete(SYSTEM_DIAGNOSE_PROMPT, wrapped, expect_json=True)
        except Exception:
            pass  # Deterministic verified claims still complete cleanly

    # Stage 1 & Stage 2 verification
    s1 = verify_stage1(claims, ledger)
    s2 = verify_stage2(s1.verified_claims, timeline, True, ledger)

    trace.log(
        phase="VERIFY",
        action="stage1_and_stage2_verification",
        evidence_ids=sorted(cited_ids),
        rationale=(
            f"Stage1={s1.status} (stripped={s1.unverified_claims_stripped}), "
            f"Stage2={s2.entailment_status} (contradictions={s2.contradictions_summary})."
        ),
    )

    # Calibrated epistemic confidence (multi-root-cause safe: margin vs REJECTED only)
    confirmed_hyps = [h for h in state.hypotheses if h.status == "CONFIRMED"]
    rejected_hyps = [h for h in state.hypotheses if h.status == "REJECTED"]
    total_req = max(1, len({m for pb in playbooks for m in pb.required_corroboration_modalities}))
    slot_coverage = max(0.0, (total_req - len(missing_modalities)) / total_req)
    citation_pass = len(s1.verified_claims) / max(1, len(claims)) if claims else 0.0
    max_rejected = max((h.score for h in rejected_hyps), default=0.0)
    min_confirmed = min((h.score for h in confirmed_hyps), default=0.45 if s1.verified_claims else 0.0)
    falsification_margin = max(0.0, min(1.0, min_confirmed - max_rejected + 0.3))

    conf_score = round(slot_coverage * 0.45 + citation_pass * 0.35 + falsification_margin * 0.20, 3)

    missing_list = [f"Missing corroborating evidence for modality: {m}" for m in missing_modalities]
    if state.budget_tripped and state.budget_trip_reason:
        missing_list.append(f"Investigation truncated by budget circuit-breaker: {state.budget_trip_reason}")

    has_failure_telemetry = bool(
        _extract_error_logs(ledger) or _extract_failed_pipelines(ledger) or _extract_anomalous_metrics(ledger)[0]
    )
    if not has_failure_telemetry:
        missing_list.append("No active error logs, failed pipeline runs, or anomalous metrics retrieved for the alerted component.")

    if not s1.verified_claims or not has_failure_telemetry or state.budget_tripped or (len(missing_modalities) >= total_req):
        rca_status = "INCONCLUSIVE"
        conf_level = "LOW" if (s1.verified_claims or not has_failure_telemetry) else "INCONCLUSIVE"
        conf_score = min(conf_score, 0.35)
    elif conf_score >= 0.72 and s1.status == "PASS" and s2.entailment_status != "FAIL":
        rca_status = "DIAGNOSED"
        conf_level = "HIGH"
    elif conf_score >= 0.45:
        rca_status = "DIAGNOSED"
        conf_level = "MEDIUM"
    else:
        rca_status = "INCONCLUSIVE"
        conf_level = "LOW"

    causal_chain = [f"{item['evidence_id']} ({item['event']})" for item in timeline[:5]]
    primary_cause = "; ".join(root_causes[:2]) if root_causes else "Insufficient corroborated evidence."

    return Level1Result(
        incident_id=state.incident_id,
        summary=f"[{state.severity}] {state.failure_class} on {state.primary_component}: {primary_cause[:160]}",
        initial_abnormal_signal=state.initial_signal,
        is_real_incident=True,
        false_alarm_evidence_refs=[],
        failure_class=state.failure_class,
        playbooks_used=state.playbooks_used,
        severity=state.severity,
        severity_justification=state.severity_justification,
        affected_components=state.affected_components,
        upstream_dependencies=state.upstream_dependencies,
        downstream_dependencies=state.downstream_dependencies,
        incident_timeline=timeline,
        evaluated_hypotheses=state.hypotheses,
        falsification_receipt=receipt,
        rca_status=rca_status,
        root_causes=root_causes,
        what_went_wrong=s1.verified_claims[0].claim if s1.verified_claims else "Evidence insufficient to confirm failure.",
        where_it_occurred=state.primary_component,
        why_it_happened=primary_cause,
        causal_chain=causal_chain,
        confirmed_findings=s1.verified_claims,
        assumptions_and_hypotheses=s1.demoted_assumptions,
        missing_evidence_and_limitations=missing_list,
        confidence_level=conf_level,
        confidence_score=conf_score,
        verifier_stage1=s1.status,
        verifier_stage2_entailment=s2.entailment_status,
        verifier_stage2_contradictions=s2.contradictions_summary,
        unverified_claims_stripped=s1.unverified_claims_stripped,
        evidence_references=ledger.all_refs(),
        loop_backs_executed=state.loop_backs_executed,
        injection_flags_detected=firewall.total_flags_detected,
        security_violations_blocked=broker.security_violations_blocked,
        trace_file=trace_file,
        usage_file=usage_file,
        state_file=state_file,
    )
