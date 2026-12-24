"""Schema-agnostic incident bundle normalizer.

Accepts any judge-supplied incident input:
- Single JSON/YAML alert or full incident bundle file
- Directory containing mixed JSON/YAML/CSV/raw .log/Git diff files
- Free-text alert or ticket file
Gracefully degrades when lineage graphs or baseline metrics are absent.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class NormalizedBundle:
    incident_id: str
    alerts: list[dict[str, Any]] = field(default_factory=list)
    logs: list[dict[str, Any]] = field(default_factory=list)
    metrics: list[dict[str, Any]] = field(default_factory=list)
    pipeline_runs: list[dict[str, Any]] = field(default_factory=list)
    dependency_graph: dict[str, Any] = field(default_factory=dict)
    git_commits: list[dict[str, Any]] = field(default_factory=list)
    configs: dict[str, str] = field(default_factory=dict)
    schemas: dict[str, Any] = field(default_factory=dict)
    cloud_status: list[dict[str, Any]] = field(default_factory=list)
    past_incidents: list[dict[str, Any]] = field(default_factory=list)
    raw_signal: dict[str, Any] = field(default_factory=dict)

    def to_broker_dict(self) -> dict[str, Any]:
        return {
            "logs": self.logs,
            "metrics": self.metrics,
            "pipeline_runs": self.pipeline_runs,
            "dependency_graph": self.dependency_graph,
            "git_commits": self.git_commits,
            "configs": self.configs,
            "schemas": self.schemas,
            "cloud_status": self.cloud_status,
            "past_incidents": self.past_incidents,
        }


def _normalize_alert(raw: dict[str, Any], default_id: str) -> dict[str, Any]:
    return {
        "alert_id": str(raw.get("alert_id") or raw.get("id") or default_id),
        "component": str(
            raw.get("component")
            or raw.get("service")
            or raw.get("pipeline")
            or raw.get("table")
            or raw.get("resource")
            or "unknown_component"
        ),
        "message": str(
            raw.get("message")
            or raw.get("signal")
            or raw.get("summary")
            or raw.get("description")
            or raw.get("title")
            or ""
        ),
        "utc_ts": str(raw.get("utc_ts") or raw.get("timestamp") or raw.get("received_at_utc") or _utc_now()),
        "severity_hint": str(raw.get("severity") or raw.get("severity_hint") or raw.get("priority") or ""),
        "source": str(raw.get("source") or "monitoring_alert"),
        "raw": raw,
    }


def _ingest_dict(data: dict[str, Any], bundle: NormalizedBundle, stem: str) -> None:
    if data.get("incident_id"):
        bundle.incident_id = str(data["incident_id"])
    if isinstance(data.get("alerts"), list):
        for i, a in enumerate(data["alerts"]):
            if isinstance(a, dict):
                bundle.alerts.append(_normalize_alert(a, f"{stem}-alert-{i+1}"))
    elif any(k in data for k in ("alert", "initial_abnormal_signal", "signal")):
        sig = data.get("alert") or data.get("initial_abnormal_signal") or data.get("signal")
        if isinstance(sig, dict):
            bundle.alerts.append(_normalize_alert(sig, f"{stem}-alert-1"))
        elif isinstance(sig, str):
            bundle.alerts.append(_normalize_alert({"message": sig, "source": "free_text"}, f"{stem}-alert-1"))
    elif any(k in data for k in ("message", "summary", "error", "component", "service")):
        bundle.alerts.append(_normalize_alert(data, f"{stem}-alert-1"))

    if isinstance(data.get("logs"), list):
        bundle.logs.extend(x for x in data["logs"] if isinstance(x, dict))
    if isinstance(data.get("metrics"), list):
        bundle.metrics.extend(x for x in data["metrics"] if isinstance(x, dict))
    if isinstance(data.get("pipeline_runs"), list):
        bundle.pipeline_runs.extend(x for x in data["pipeline_runs"] if isinstance(x, dict))
    if isinstance(data.get("dependency_graph"), dict):
        bundle.dependency_graph = data["dependency_graph"]
    if isinstance(data.get("git_commits"), list):
        bundle.git_commits.extend(x for x in data["git_commits"] if isinstance(x, dict))
    if isinstance(data.get("git_diff"), dict):
        gd = dict(data["git_diff"])
        if "commit_sha" in gd and "sha" not in gd:
            gd["sha"] = gd["commit_sha"]
        bundle.git_commits.append(gd)
    elif isinstance(data.get("git_diff"), list):
        for gd in data["git_diff"]:
            if isinstance(gd, dict):
                item = dict(gd)
                if "commit_sha" in item and "sha" not in item:
                    item["sha"] = item["commit_sha"]
                bundle.git_commits.append(item)
    if isinstance(data.get("configs"), dict):
        for k, v in data["configs"].items():
            bundle.configs[str(k)] = v if isinstance(v, str) else json.dumps(v, indent=2)
    if isinstance(data.get("schemas"), dict):
        bundle.schemas.update(data["schemas"])
    if isinstance(data.get("cloud_status"), list):
        bundle.cloud_status.extend(x for x in data["cloud_status"] if isinstance(x, dict))
    elif isinstance(data.get("cloud_status"), dict):
        bundle.cloud_status.append(data["cloud_status"])
    if isinstance(data.get("past_incidents"), list):
        bundle.past_incidents.extend(x for x in data["past_incidents"] if isinstance(x, dict))


def normalize_bundle(bundle_path: str | Path) -> NormalizedBundle:
    """Load any file or directory incident bundle into a canonical NormalizedBundle."""
    path = Path(bundle_path)
    default_id = f"inc-{path.stem}"
    bundle = NormalizedBundle(incident_id=default_id)

    def _load_file(fp: Path) -> None:
        suffix = fp.suffix.lower()
        text = fp.read_text(encoding="utf-8", errors="replace")
        if suffix == ".json":
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                _ingest_dict(loaded, bundle, fp.stem)
                if not bundle.raw_signal:
                    bundle.raw_signal = loaded
            elif isinstance(loaded, list):
                for idx, item in enumerate(loaded):
                    if isinstance(item, dict):
                        if "level" in item or "message" in item:
                            bundle.logs.append(item)
                        elif "metric" in item or "value" in item:
                            bundle.metrics.append(item)
                        else:
                            bundle.alerts.append(_normalize_alert(item, f"{fp.stem}-{idx+1}"))
        elif suffix in (".yaml", ".yml"):
            loaded = yaml.safe_load(text)
            if isinstance(loaded, dict):
                _ingest_dict(loaded, bundle, fp.stem)
                if not bundle.raw_signal:
                    bundle.raw_signal = loaded
        elif suffix == ".jsonl":
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        bundle.logs.append(item)
                except json.JSONDecodeError:
                    bundle.logs.append({"service": fp.stem, "level": "INFO", "message": line, "utc_ts": _utc_now()})
        elif suffix == ".csv":
            reader = csv.DictReader(text.splitlines())
            for row in reader:
                bundle.metrics.append(dict(row))
        elif suffix in (".log", ".txt", ".md"):
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if not bundle.alerts and lines:
                bundle.alerts.append(
                    _normalize_alert({"message": lines[0], "source": "free_text", "component": fp.stem}, f"{fp.stem}-1")
                )
            for ln in lines:
                bundle.logs.append({"service": fp.stem, "level": "INFO", "message": ln, "utc_ts": _utc_now()})
        elif suffix in (".sql", ".py", ".ini", ".toml", ".conf"):
            bundle.configs[fp.name] = text

    if path.is_file():
        _load_file(path)
    elif path.is_dir():
        for fp in sorted(path.rglob("*")):
            if fp.is_file() and not fp.name.startswith("."):
                _load_file(fp)
    else:
        raise FileNotFoundError(f"Incident bundle not found: {bundle_path}")

    if not bundle.alerts:
        bundle.alerts.append(
            _normalize_alert({"message": f"Incident bundle {path.name}", "source": "bundle"}, f"{bundle.incident_id}-1")
        )
    if not bundle.raw_signal:
        bundle.raw_signal = bundle.alerts[0]

    return bundle
