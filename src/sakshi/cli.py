"""Unified CLI runner for Sakshi (supports --stage L1|L2 and pre-merge --mock-l1).

Usage:
    sakshi --stage L2 --bundle ./bundles/02_schema_contract_change/incident_bundle.json \
           --platform ./demo_platform --out ./outputs
    sakshi --stage L2 --mock-l1 tests/e2e/mock_l1_result.json --platform ./demo_platform --out ./outputs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from sakshi.contracts import Level1Result, ReadOnlyBrokerProtocol
from sakshi.remediation.level2_remediation import build_approval_package
from sakshi.renderer.package_exporter import export_approval_package


class _MockReadOnlyBroker:
    """Minimal read-only broker stub used only when --mock-l1 is active before Track A merge."""

    def __init__(self, platform_dir: Optional[Path] = None) -> None:
        self.platform_dir = Path(platform_dir) if platform_dir else None

    def query_logs(self, service: str, start_utc: str = "", end_utc: str = "", limit: int = 50) -> dict[str, Any]:
        return {"service": service, "entries": []}

    def query_metrics(self, component: str, start_utc: str = "", end_utc: str = "") -> dict[str, Any]:
        return {"component": component, "points": []}

    def get_pipeline_runs(self, pipeline: Optional[str] = None, limit: int = 20) -> dict[str, Any]:
        return {"pipeline": pipeline, "runs": []}

    def get_dependency_graph(self, component: Optional[str] = None) -> dict[str, Any]:
        return {"component": component, "edges": []}

    def read_config(self, path: str) -> dict[str, Any]:
        if self.platform_dir:
            candidate = (self.platform_dir / "repo" / path).resolve()
            if candidate.exists() and candidate.is_file():
                return {"path": path, "content": candidate.read_text(encoding="utf-8", errors="replace")[:4096]}
        return {"path": path, "content": ""}

    def git_log_diff(self, ref: str = "HEAD~5..HEAD", path: Optional[str] = None) -> dict[str, Any]:
        return {"ref": ref, "diff": ""}

    def inspect_schema_dq(self, table: str) -> dict[str, Any]:
        return {"table": table, "columns": []}

    def check_cloud_status(self, service: Optional[str] = None) -> dict[str, Any]:
        return {"service": service, "status": "OPERATIONAL"}

    def search_past_incidents(self, query: str, limit: int = 5) -> dict[str, Any]:
        return {"query": query, "matches": []}


def _run_track_a_or_mock(
    bundle_path: Optional[Path],
    platform_dir: Path,
    output_dir: Path,
    mock_l1_path: Optional[Path] = None,
    state_path: Optional[Path] = None,
    operator_note: Optional[str] = None,
) -> tuple[Level1Result, Optional[ReadOnlyBrokerProtocol]]:
    if mock_l1_path is not None:
        l1 = Level1Result.model_validate_json(Path(mock_l1_path).read_text(encoding="utf-8"))
        return l1, _MockReadOnlyBroker(platform_dir=platform_dir)

    try:
        from sakshi.graph.workflow import run_level1  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Track A `sakshi.graph.workflow.run_level1` is not merged on this branch yet. "
            "Pass `--mock-l1 tests/e2e/mock_l1_result.json` to run Track B standalone."
        ) from exc

    if bundle_path is None:
        raise ValueError("--bundle is required when running real Level 1 workflow")

    return run_level1(
        bundle_path=str(bundle_path),
        platform_dir=str(platform_dir),
        output_dir=str(output_dir),
        state_path=str(state_path) if state_path else None,
        operator_note=operator_note,
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Sakshi — Read-Only Incident Intelligence CLI")
    parser.add_argument("--stage", choices=["L1", "L2"], default="L2", help="Run Level 1 only or full Level 1 + Level 2")
    parser.add_argument("--bundle", type=Path, default=None, help="Path to incident bundle JSON/dir")
    parser.add_argument("--platform", type=Path, default=Path("demo_platform"), help="Path to local read-only platform")
    parser.add_argument("--out", type=Path, default=Path("outputs"), help="Directory for generated outputs")
    parser.add_argument("--mock-l1", type=Path, default=None, help="Optional fixture matching contracts.Level1Result")
    parser.add_argument("--state-path", type=Path, default=None, help="Optional incident_state.json for HITL resume")
    parser.add_argument("--operator-note", type=str, default=None, help="Optional operator note for resumed investigation")
    args = parser.parse_args(argv)

    l1, broker = _run_track_a_or_mock(
        bundle_path=args.bundle,
        platform_dir=args.platform,
        output_dir=args.out,
        mock_l1_path=args.mock_l1,
        state_path=args.state_path,
        operator_note=args.operator_note,
    )

    pkg = build_approval_package(
        l1=l1,
        broker=broker,
        platform_dir=args.platform,
        include_level2=(args.stage == "L2"),
    )
    json_path, md_path = export_approval_package(pkg, args.out)
    print(json.dumps({"incident_id": l1.incident_id, "stage": args.stage, "json": str(json_path), "markdown": str(md_path)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
