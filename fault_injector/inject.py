"""Isolated Fault Injector CLI & Generator.

Generates deterministic, self-contained incident bundles into a target directory
without leaking any ground-truth answers (`eval_expected`) into the bundle or
into `demo_platform/`.

Usage:
    python -m fault_injector.inject --scenario 02_schema_contract_change --out ./bundles/02
    python -m fault_injector.inject --all --out ./bundles
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fault_injector.scenarios import SCENARIOS


def inject_scenario(scenario_id: str, output_dir: Path) -> Path:
    """Emit a clean, ground-truth-free incident bundle for `scenario_id`."""
    if scenario_id not in SCENARIOS:
        raise KeyError(f"Unknown scenario '{scenario_id}'. Available: {sorted(SCENARIOS)}")

    spec = SCENARIOS[scenario_id]
    bundle_dir = Path(output_dir) / scenario_id
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # Strip eval_expected so ZERO ground-truth labels leak into observable bundle
    observable_bundle: dict[str, Any] = {
        "incident_id": spec["incident_id"],
        "scenario_tag": scenario_id,
        "title": spec["title"],
        "alerts": spec.get("alerts", []),
        "logs": spec.get("logs", []),
        "metrics": spec.get("metrics", []),
    }
    if "git_diff" in spec:
        observable_bundle["git_diff"] = spec["git_diff"]
    if "cloud_status" in spec:
        observable_bundle["cloud_status"] = spec["cloud_status"]

    bundle_file = bundle_dir / "incident_bundle.json"
    bundle_file.write_text(json.dumps(observable_bundle, indent=2), encoding="utf-8")

    # Also write raw log/metric files so file-based tools can inspect them directly
    if spec.get("logs"):
        with (bundle_dir / "events.jsonl").open("w", encoding="utf-8") as f:
            for entry in spec["logs"]:
                f.write(json.dumps(entry) + "\n")
    if spec.get("metrics"):
        (bundle_dir / "metrics.json").write_text(
            json.dumps(spec["metrics"], indent=2), encoding="utf-8"
        )

    return bundle_file


def inject_all(output_dir: Path) -> dict[str, Path]:
    """Generate all 14 isolated incident bundles."""
    return {sid: inject_scenario(sid, output_dir) for sid in sorted(SCENARIOS)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Sakshi Isolated Fault Injector (14 scenarios)")
    parser.add_argument("--scenario", help="Single scenario ID (e.g. 02_schema_contract_change)")
    parser.add_argument("--all", action="store_true", help="Generate all 14 scenarios")
    parser.add_argument("--out", default="bundles", help="Target directory for emitted bundles")
    args = parser.parse_args()

    out_dir = Path(args.out)
    if args.all:
        paths = inject_all(out_dir)
        print(f"Generated {len(paths)} isolated incident bundles under {out_dir}")
    elif args.scenario:
        path = inject_scenario(args.scenario, out_dir)
        print(f"Generated isolated bundle: {path}")
    else:
        parser.error("Specify either --scenario <id> or --all")


if __name__ == "__main__":
    main()
