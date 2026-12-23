"""Blueprint-First deterministic state machine entrypoint (`run_level1`).

Orchestrates:
  Intake & Coalesce -> Triage -> Detect -> Route -> Investigate <-> Loop-Back -> Diagnose & Verify
Supports stateful `REQUEST_MORE_INVESTIGATION` resume via `state_path` + `operator_note`
with an incremental budget cap and non-overridable read-only proxy.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from playbooks.schema import PlaybookRegistry
from sakshi.config import SakshiConfig
from sakshi.contracts import BudgetExceededError, Level1Result
from sakshi.graph.nodes import (
    evaluate_evidence_sufficiency,
    node_detect,
    node_diagnose_and_verify,
    node_investigate,
    node_route,
    node_triage,
)
from sakshi.graph.state import WorkflowState
from sakshi.intake.coalescer import coalesce_alerts
from sakshi.intake.normalizer import normalize_bundle
from sakshi.ledger.evidence_ledger import EvidenceLedger
from sakshi.ledger.trace_logger import TraceLogger
from sakshi.ledger.usage_tracker import UsageTracker
from sakshi.llm.client import LLMClient
from sakshi.security.injection_firewall import InjectionFirewall
from sakshi.security.ro_broker import ReadOnlyBroker
from sakshi.security.scrubber import TelemetrySafeScrubber


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_level1(
    bundle_path: str,
    platform_dir: str,
    output_dir: str,
    state_path: Optional[str] = None,
    operator_note: Optional[str] = None,
    config: Optional[SakshiConfig] = None,
) -> tuple[Level1Result, ReadOnlyBroker]:
    """Execute Sakshi Level 1 Incident Detection & Root Cause Diagnosis."""
    cfg = config or SakshiConfig()
    bundle = normalize_bundle(bundle_path)

    out_root = Path(output_dir) / bundle.incident_id
    out_root.mkdir(parents=True, exist_ok=True)
    trace_file = out_root / "reasoning_trace.jsonl"
    usage_file = out_root / "usage_declaration.json"
    state_file = Path(state_path) if state_path else (out_root / "incident_state.json")

    scrubber = TelemetrySafeScrubber()
    firewall = InjectionFirewall()
    prompt_hash, verifier_hash = LLMClient.prompt_hashes()
    tracker = UsageTracker(
        incident_id=bundle.incident_id,
        config=cfg,
        prompt_hash=prompt_hash,
        verifier_prompt_hash=verifier_hash,
    )
    llm = LLMClient(cfg.llm, tracker)
    registry = PlaybookRegistry(cfg.playbooks_dir)

    resuming = bool(state_path and Path(state_path).exists())
    if resuming:
        state, ledger_items = WorkflowState.load(state_path)  # type: ignore[arg-type]
        ledger = EvidenceLedger.from_serializable(ledger_items, mask_turn_age=cfg.observation_mask_turn_age)
        trace = TraceLogger(trace_file, start_index=state.trace_step_index)
        tracker.extend_for_resume()
        if operator_note:
            clean_note = scrubber.scrub_text(operator_note)
            state.operator_notes.append(clean_note)
            trace.log(
                phase="HITL_RESUME",
                action="resume_with_operator_note",
                rationale=f"Operator requested more investigation (RO proxy non-overridable): {clean_note}",
            )
    else:
        if trace_file.exists():
            trace_file.unlink()
        ledger = EvidenceLedger(mask_turn_age=cfg.observation_mask_turn_age)
        trace = TraceLogger(trace_file)
        state = WorkflowState(
            incident_id=bundle.incident_id,
            bundle_path=str(bundle_path),
            platform_dir=str(platform_dir),
            output_dir=str(output_dir),
        )

    broker = ReadOnlyBroker(
        platform_dir=platform_dir,
        scrubber=scrubber,
        firewall=firewall,
        ledger=ledger,
        trace=trace,
        budget=cfg.budget,
        bundle_data=bundle.to_broker_dict(),
    )
    if resuming:
        broker.extend_tool_budget(cfg.budget.resume_extra_tool_calls)

    # 1. Intake & Coalesce (fresh runs)
    if not resuming:
        scrubbed_signal = scrubber.scrub_obj(bundle.raw_signal)
        sig_scan = firewall.scan_obj(scrubbed_signal, prefix="initial_signal")
        sig_ref = ledger.record(
            source="initial_signal",
            content=scrubbed_signal,
            utc_ts=_utc_now(),
            injection_suspected=sig_scan.injection_suspected,
            entities=[a.get("component", "") for a in bundle.alerts if a.get("component")],
            summary=str(bundle.alerts[0].get("message", "Initial abnormal signal"))[:140],
        )
        state.initial_signal = scrubbed_signal
        state.initial_signal_ev_id = sig_ref.evidence_id
        trace.log(
            phase="INTAKE",
            action="ingest_and_normalize_bundle",
            evidence_ids=[sig_ref.evidence_id],
            payload_sha256=sig_ref.sha256,
            rationale=f"Ingested {len(bundle.alerts)} alert(s) for {bundle.incident_id}.",
            flags=["INJECTION_SUSPECTED"] if sig_scan.injection_suspected else [],
        )

        coalesced = coalesce_alerts(bundle.alerts, bundle.dependency_graph)
        state.primary_component = coalesced.primary_component
        state.origin_candidates = coalesced.origin_candidates
        trace.log(
            phase="COALESCE",
            action="graph_aware_alert_coalesce",
            rationale=(
                f"Primary origin candidate='{coalesced.primary_component}' "
                f"(grouped={len(coalesced.grouped_alerts)}, dropped={coalesced.dropped_unrelated_alerts})."
            ),
        )

    playbooks = [registry.fallback] if registry.fallback else []
    missing_modalities: list[str] = []

    try:
        if not resuming:
            node_triage(state, broker, ledger, trace)
            node_detect(state, ledger, trace)

        if state.is_real_incident:
            playbooks = node_route(state, registry, ledger, trace, cfg)
            node_investigate(state, playbooks, broker, ledger, trace, include_past_incidents=False)

            sufficient, missing_modalities = evaluate_evidence_sufficiency(state, playbooks, ledger)
            while not sufficient and state.loop_backs_executed < cfg.budget.max_loop_backs:
                tracker.check_budget()
                state.loop_backs_executed += 1
                trace.log(
                    phase="LOOP_BACK",
                    action=f"loop_back_{state.loop_backs_executed}",
                    rationale=f"Missing evidence modalities {missing_modalities}; running follow-up investigation.",
                )
                node_investigate(
                    state,
                    playbooks,
                    broker,
                    ledger,
                    trace,
                    include_past_incidents=(state.loop_backs_executed >= 1),
                )
                sufficient, missing_modalities = evaluate_evidence_sufficiency(state, playbooks, ledger)

    except BudgetExceededError as exc:
        state.budget_tripped = True
        state.budget_trip_reason = str(exc)
        tracker.budget_tripped = True
        tracker.budget_trip_reason = str(exc)
        trace.log(
            phase="BUDGET",
            action="budget_circuit_breaker_tripped",
            rationale=str(exc),
            flags=["BUDGET_TRIPPED"],
        )

    # Save checkpoint state for stateful REQUEST_MORE_INVESTIGATION resumption
    state.trace_step_index = len(trace.events)
    state.save(state_file, ledger.to_serializable())

    result = node_diagnose_and_verify(
        state=state,
        playbooks=[pb for pb in playbooks if pb is not None],
        ledger=ledger,
        firewall=firewall,
        broker=broker,
        llm=llm,
        tracker=tracker,
        trace=trace,
        missing_modalities=missing_modalities,
        trace_file=str(trace_file),
        usage_file=str(usage_file),
        state_file=str(state_file),
    )

    tracker.export(usage_file, tool_calls=broker.tool_calls)
    return result, broker
