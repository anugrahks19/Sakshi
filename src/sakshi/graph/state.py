"""Typed workflow state with JSON checkpointing for stateful REQUEST_MORE_INVESTIGATION resume."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

from sakshi.contracts import Hypothesis


@dataclass
class WorkflowState:
    incident_id: str
    bundle_path: str
    platform_dir: str
    output_dir: str
    primary_component: str = "unknown_component"
    origin_candidates: list[str] = field(default_factory=list)
    initial_signal: dict[str, Any] = field(default_factory=dict)
    initial_signal_ev_id: str = ""
    is_real_incident: bool = True
    false_alarm_evidence_refs: list[str] = field(default_factory=list)
    failure_class: str = "generic_fallback"
    playbooks_used: list[str] = field(default_factory=list)
    playbook_confidence: float = 0.0
    severity: Literal["SEV1", "SEV2", "SEV3", "SEV4", "NONE"] = "SEV3"
    severity_justification: str = ""
    affected_components: list[str] = field(default_factory=list)
    upstream_dependencies: list[str] = field(default_factory=list)
    downstream_dependencies: list[str] = field(default_factory=list)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    loop_backs_executed: int = 0
    tools_executed: list[str] = field(default_factory=list)
    operator_notes: list[str] = field(default_factory=list)
    budget_tripped: bool = False
    budget_trip_reason: Optional[str] = None
    trace_step_index: int = 0

    def save(self, state_path: str | Path, ledger_snapshot: list[dict[str, Any]]) -> Path:
        path = Path(state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "incident_id": self.incident_id,
            "bundle_path": self.bundle_path,
            "platform_dir": self.platform_dir,
            "output_dir": self.output_dir,
            "primary_component": self.primary_component,
            "origin_candidates": self.origin_candidates,
            "initial_signal": self.initial_signal,
            "initial_signal_ev_id": self.initial_signal_ev_id,
            "is_real_incident": self.is_real_incident,
            "false_alarm_evidence_refs": self.false_alarm_evidence_refs,
            "failure_class": self.failure_class,
            "playbooks_used": self.playbooks_used,
            "playbook_confidence": self.playbook_confidence,
            "severity": self.severity,
            "severity_justification": self.severity_justification,
            "affected_components": self.affected_components,
            "upstream_dependencies": self.upstream_dependencies,
            "downstream_dependencies": self.downstream_dependencies,
            "hypotheses": [h.model_dump() for h in self.hypotheses],
            "loop_backs_executed": self.loop_backs_executed,
            "tools_executed": self.tools_executed,
            "operator_notes": self.operator_notes,
            "budget_tripped": self.budget_tripped,
            "budget_trip_reason": self.budget_trip_reason,
            "trace_step_index": self.trace_step_index,
            "ledger": ledger_snapshot,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, state_path: str | Path) -> tuple["WorkflowState", list[dict[str, Any]]]:
        raw = json.loads(Path(state_path).read_text(encoding="utf-8"))
        ledger_items = raw.pop("ledger", [])
        hyps = [Hypothesis.model_validate(h) for h in raw.pop("hypotheses", [])]
        state = cls(hypotheses=hyps, **raw)
        return state, ledger_items
