"""Crash-safe incremental streaming reasoning_trace.jsonl writer (all 7 FAQ Q47 items)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from sakshi.contracts import TraceEvent


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TraceLogger:
    """Streams every observable investigation step immediately to disk as JSONL."""

    def __init__(self, trace_path: str | Path, start_index: int = 0) -> None:
        self.trace_path = Path(trace_path)
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        self._step_index = start_index
        self.events: list[TraceEvent] = []

    def log(
        self,
        phase: Literal[
            "INTAKE",
            "COALESCE",
            "TRIAGE",
            "DETECT",
            "ROUTE",
            "INVESTIGATE",
            "LOOP_BACK",
            "DIAGNOSE",
            "VERIFY",
            "SECURITY",
            "BUDGET",
            "HITL_RESUME",
        ],
        action: str,
        tool_name: Optional[str] = None,
        tool_args: Optional[dict[str, Any]] = None,
        evidence_ids: Optional[list[str]] = None,
        payload_sha256: Optional[str] = None,
        hypotheses_snapshot: Optional[list[dict[str, Any]]] = None,
        rationale: str = "",
        flags: Optional[list[str]] = None,
    ) -> TraceEvent:
        self._step_index += 1
        event = TraceEvent(
            step_index=self._step_index,
            utc_ts=_utc_now(),
            phase=phase,
            action=action,
            tool_name=tool_name,
            tool_args=tool_args,
            evidence_ids=list(evidence_ids or []),
            payload_sha256=payload_sha256,
            hypotheses_snapshot=list(hypotheses_snapshot or []),
            rationale=rationale,
            flags=list(flags or []),
        )
        self.events.append(event)
        with self.trace_path.open("a", encoding="utf-8") as fh:
            fh.write(event.model_dump_json() + "\n")
            fh.flush()
        return event
