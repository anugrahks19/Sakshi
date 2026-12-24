"""Pydantic schema and auto-discovery registry for Sakshi YAML Playbooks (PS Rule 5).

Adding a 10th failure class requires ONLY dropping a valid YAML file into `playbooks/`.
Zero orchestration code changes needed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

ALLOWED_TOOLS = {
    "query_logs",
    "query_metrics",
    "get_pipeline_runs",
    "get_dependency_graph",
    "read_config",
    "git_log_diff",
    "inspect_schema_dq",
    "check_cloud_status",
    "search_past_incidents",
}


class PlaybookSpec(BaseModel):
    class_id: str = Field(..., min_length=3)
    display_name: str
    description: str
    is_fallback: bool = False
    signal_cues: list[str] = Field(default_factory=list)
    default_tools: list[str] = Field(..., min_length=1)
    hypothesis_dimensions: list[str] = Field(..., min_length=1)
    required_corroboration_modalities: list[
        Literal["logs", "metrics", "pipeline_runs", "git", "schema", "config", "cloud_status", "graph"]
    ] = Field(..., min_length=1)
    severity_factors: list[str] = Field(..., min_length=1)
    file_name: str = ""

    @field_validator("signal_cues", mode="before")
    @classmethod
    def _coerce_cues(cls, cues: list[object]) -> list[str]:
        return [str(c) for c in (cues or [])]

    @field_validator("default_tools")
    @classmethod
    def _validate_tools(cls, tools: list[str]) -> list[str]:
        invalid = [t for t in tools if t not in ALLOWED_TOOLS]
        if invalid:
            raise ValueError(f"Playbook references disallowed/unknown tools: {invalid}")
        return tools


class PlaybookRegistry:
    """Auto-discovers and validates all YAML playbooks in a directory."""

    def __init__(self, playbooks_dir: str | Path) -> None:
        self.playbooks_dir = Path(playbooks_dir)
        self._playbooks: dict[str, PlaybookSpec] = {}
        self.fallback: PlaybookSpec | None = None
        self.reload()

    def reload(self) -> None:
        self._playbooks.clear()
        self.fallback = None
        if not self.playbooks_dir.exists():
            raise FileNotFoundError(f"Playbooks directory not found: {self.playbooks_dir}")
        for fp in sorted(self.playbooks_dir.glob("*.yaml")):
            raw = yaml.safe_load(fp.read_text(encoding="utf-8"))
            spec = PlaybookSpec.model_validate({**raw, "file_name": fp.name})
            self._playbooks[spec.class_id] = spec
            if spec.is_fallback:
                self.fallback = spec
        if self.fallback is None:
            raise ValueError("Playbooks directory must include a fallback playbook with is_fallback: true.")

    def all_playbooks(self) -> list[PlaybookSpec]:
        return list(self._playbooks.values())

    def get(self, class_id: str) -> PlaybookSpec | None:
        return self._playbooks.get(class_id)

    def route_top_k(self, signal_text: str, k: int = 2, min_confidence: float = 0.70) -> tuple[list[PlaybookSpec], float]:
        """Composable Top-K router; falls back to 00_generic_fallback.yaml when confidence < min_confidence."""
        lower = signal_text.lower()
        scored: list[tuple[float, PlaybookSpec]] = []
        for pb in self._playbooks.values():
            if pb.is_fallback:
                continue
            hits = sum(1 for cue in pb.signal_cues if cue.lower() in lower)
            if hits == 0:
                continue
            # Smooth confidence: 1 cue -> 0.55, 2 cues -> 0.78, 3+ cues -> 0.90+
            conf = min(0.95, 0.35 + 0.22 * hits)
            scored.append((conf, pb))

        scored.sort(key=lambda pair: (pair[0], pair[1].class_id != "data_pipeline_failure"), reverse=True)
        if not scored or scored[0][0] < min_confidence:
            assert self.fallback is not None
            top_conf = scored[0][0] if scored else 0.30
            return [self.fallback], round(top_conf, 3)

        selected = [pb for conf, pb in scored[:k] if conf >= 0.50]
        return selected, round(scored[0][0], 3)
