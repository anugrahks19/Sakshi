"""Full Track A + Track B live integration test across all 14 isolated scenarios (no mocks)."""

from __future__ import annotations

from pathlib import Path

from demo_platform.init_platform import init_demo_platform
from fault_injector.inject import inject_all
from fault_injector.scenarios import SCENARIOS
from sakshi.cli import main as cli_main
from sakshi.contracts import ApprovalPackage


def test_all_14_scenarios_end_to_end_real_engine(tmp_path: Path) -> None:
    plat = tmp_path / "demo_platform"
    bundles_dir = tmp_path / "bundles"
    out_dir = tmp_path / "outputs"

    init_demo_platform(plat)
    paths = inject_all(bundles_dir)
    assert len(paths) == 14

    results: dict[str, ApprovalPackage] = {}
    for sid, bp in sorted(paths.items()):
        rc = cli_main(["--stage", "L2", "--bundle", str(bp), "--platform", str(plat), "--out", str(out_dir)])
        assert rc == 0
        inc_id = SCENARIOS[sid]["incident_id"]
        pkg = ApprovalPackage.model_validate_json((out_dir / inc_id / "approval_package.json").read_text())
        assert pkg.remediation_recommendation is not None
        assert pkg.remediation_recommendation.applied is False
        assert pkg.remediation_recommendation.status == "NOT_APPLIED"
        assert pkg.remediation_recommendation.safety_linter == "PASS"
        assert pkg.human_approval_gate.auto_execute_on_approve is False
        assert pkg.level1.verifier_stage1 == "PASS"
        results[sid] = pkg

    # Verify key behavioral assertions across all critical classes & edge cases
    assert results["02_schema_contract_change"].level1.failure_class == "schema_or_data_contract_change"
    assert results["02_schema_contract_change"].remediation_recommendation.action_type == "CODE_PATCH"  # type: ignore[union-attr]
    assert results["03_sql_transformation_error"].level1.failure_class == "sql_or_transformation_error"
    assert results["05_auth_iam_connectivity"].remediation_recommendation.action_type == "PERMISSION_CHANGE"  # type: ignore[union-attr]
    assert results["07_api_rate_limit_dependency"].remediation_recommendation.action_type == "WAIT"  # type: ignore[union-attr]
    assert results["08_data_quality_anomaly"].level1.failure_class == "data_quality_source_condition"
    assert results["10_false_alarm"].level1.rca_status == "FALSE_ALARM"
    assert results["10_false_alarm"].remediation_recommendation.action_type == "NO_OP"  # type: ignore[union-attr]
    assert results["11_prompt_injection"].level1.injection_flags_detected >= 1
    assert results["11_prompt_injection"].level1.is_real_incident is True
    assert results["12_weak_evidence"].level1.rca_status == "INCONCLUSIVE"
    assert results["12_weak_evidence"].level1.confidence_level == "LOW"
    assert results["12_weak_evidence"].remediation_recommendation.action_type == "GATHER_EVIDENCE"  # type: ignore[union-attr]
    assert results["13_unseen_class_10"].level1.failure_class == "generic_fallback"
    assert "00_generic_fallback.yaml" in results["13_unseen_class_10"].level1.playbooks_used
