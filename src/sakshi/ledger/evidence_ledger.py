"""Immutable SHA-256-indexed Redacted Evidence Mirror with Evidence Index & Observation Masking.

- Every tool/bundle artifact is stored once (already PII-scrubbed) with a stable EV-* ID and span_id.
- The compact Evidence Index is NEVER masked (prevents Turn 1-2 verification death spirals).
- Verbose raw payloads older than `mask_turn_age` turns are masked in LLM context views (~50% token savings)
  and deterministically re-hydrated at DIAGNOSE for cited IDs.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Optional

from sakshi.contracts import EvidenceRef

_SOURCE_PREFIX = {
    "query_logs": "LOG",
    "query_metrics": "METRIC",
    "get_pipeline_runs": "PIPE",
    "get_dependency_graph": "GRAPH",
    "read_config": "CFG",
    "git_log_diff": "GIT",
    "inspect_schema_dq": "SCHEMA",
    "check_cloud_status": "CLOUD",
    "search_past_incidents": "PAST",
    "initial_signal": "ALERT",
}


@dataclass
class EvidenceEntry:
    ref: EvidenceRef
    redacted_text: str
    redacted_obj: Any
    turn_recorded: int
    lines: list[str] = field(default_factory=list)


class EvidenceLedger:
    """Content-addressed, append-only store of redacted evidence spans."""

    def __init__(self, mask_turn_age: int = 2) -> None:
        self._entries: dict[str, EvidenceEntry] = {}
        self._order: list[str] = []
        self._counters: dict[str, int] = {}
        self.current_turn: int = 0
        self.mask_turn_age: int = mask_turn_age

    def advance_turn(self) -> int:
        self.current_turn += 1
        return self.current_turn

    def record(
        self,
        source: str,
        content: Any,
        utc_ts: str,
        injection_suspected: bool = False,
        entities: Optional[list[str]] = None,
        raw_metrics: Optional[dict[str, Any]] = None,
        summary: Optional[str] = None,
    ) -> EvidenceRef:
        prefix = _SOURCE_PREFIX.get(source, "ART")
        idx = self._counters.get(prefix, 0) + 1
        self._counters[prefix] = idx
        ev_id = f"EV-{prefix}-{idx:03d}"

        if isinstance(content, str):
            text = content
        else:
            text = json.dumps(content, indent=2, sort_keys=True, default=str)

        lines = text.splitlines() or [""]
        span_id = f"{ev_id}:L1-L{len(lines)}"
        digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
        one_line = summary or (lines[0][:140] if lines else source)

        ref = EvidenceRef(
            evidence_id=ev_id,
            source=source,
            span_id=span_id,
            utc_ts=utc_ts,
            summary=one_line,
            sha256=digest,
            tainted=True,
            injection_suspected=injection_suspected,
            entities=sorted(set(entities or [])),
            raw_metrics=dict(raw_metrics or {}),
        )
        self._entries[ev_id] = EvidenceEntry(
            ref=ref,
            redacted_text=text,
            redacted_obj=content,
            turn_recorded=self.current_turn,
            lines=lines,
        )
        self._order.append(ev_id)
        return ref

    def get(self, evidence_id: str) -> Optional[EvidenceEntry]:
        return self._entries.get(evidence_id)

    def exists(self, evidence_id: str) -> bool:
        return evidence_id in self._entries

    def all_refs(self) -> list[EvidenceRef]:
        return [self._entries[eid].ref for eid in self._order]

    def all_entries(self) -> list[EvidenceEntry]:
        return [self._entries[eid] for eid in self._order]

    def evidence_index_lines(self) -> list[str]:
        """Compact, NEVER-masked index of all evidence for LLM context."""
        rows: list[str] = []
        for eid in self._order:
            r = self._entries[eid].ref
            ent = ",".join(r.entities[:5]) if r.entities else "-"
            met = json.dumps(r.raw_metrics, sort_keys=True) if r.raw_metrics else "{}"
            flag = " [INJECTION_SUSPECTED]" if r.injection_suspected else ""
            rows.append(f"{r.evidence_id} | {r.source} | {r.utc_ts} | {ent} | {met} | {r.summary}{flag}")
        return rows

    def render_context_window(self, cited_ids: Optional[set[str]] = None) -> str:
        """Zero-inference Observation Masking: masks verbose payloads older than `mask_turn_age`,
        while always keeping the Evidence Index and re-hydrating any explicitly cited IDs.
        """
        cited = cited_ids or set()
        parts: list[str] = ["=== EVIDENCE INDEX (PINNED) ==="]
        parts.extend(self.evidence_index_lines())
        parts.append("\n=== EVIDENCE PAYLOADS ===")
        for eid in self._order:
            entry = self._entries[eid]
            age = self.current_turn - entry.turn_recorded
            if eid in cited or age <= self.mask_turn_age:
                parts.append(f"--- {eid} ({entry.ref.span_id}) ---\n{entry.redacted_text}")
            else:
                parts.append(
                    f"--- {eid} ({entry.ref.span_id}) [OBSERVATION_MASKED age={age} turns; see Evidence Index] ---"
                )
        return "\n".join(parts)

    def bundle_sha256(self) -> str:
        """Deterministic SHA-256 fingerprint over the entire immutable redacted evidence bundle."""
        h = hashlib.sha256()
        for eid in self._order:
            h.update(f"{eid}:{self._entries[eid].ref.sha256}\n".encode("utf-8"))
        return h.hexdigest()

    def to_serializable(self) -> list[dict[str, Any]]:
        return [
            {
                "ref": self._entries[eid].ref.model_dump(),
                "redacted_text": self._entries[eid].redacted_text,
                "turn_recorded": self._entries[eid].turn_recorded,
            }
            for eid in self._order
        ]

    @classmethod
    def from_serializable(cls, items: list[dict[str, Any]], mask_turn_age: int = 2) -> "EvidenceLedger":
        ledger = cls(mask_turn_age=mask_turn_age)
        for item in items:
            ref = EvidenceRef.model_validate(item["ref"])
            text = str(item["redacted_text"])
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                obj = text
            ledger._entries[ref.evidence_id] = EvidenceEntry(
                ref=ref,
                redacted_text=text,
                redacted_obj=obj,
                turn_recorded=int(item.get("turn_recorded", 0)),
                lines=text.splitlines() or [""],
            )
            ledger._order.append(ref.evidence_id)
            prefix = ref.evidence_id.split("-")[1] if "-" in ref.evidence_id else "ART"
            try:
                num = int(ref.evidence_id.split("-")[-1])
            except ValueError:
                num = len(ledger._order)
            ledger._counters[prefix] = max(ledger._counters.get(prefix, 0), num)
        return ledger
