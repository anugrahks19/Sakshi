"""E2E tests for Level 02 Hard Gate, Multi-Domain Read-Only Validators, and Safety Linter."""

from __future__ import annotations

from pathlib import Path

from sakshi.contracts import Level1Result, RemediationProposal
from sakshi.remediation.level2_remediation import build_approval_package, generate_remediation
from sakshi.remediation.validators import (
    lint_safety,
    validate_iam_policy,
    validate_python_dag,
    validate_sql_readonly,
    validate_yaml_config,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "mock_l1_result.json"


def _load_mock_l1() -> Level1Result:
    return Level1Result.model_validate_json(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_l2_hard_gate_suppresses_mutating_fix_on_false_alarm() -> None:
    l1 = _load_mock_l1().model_copy(
        update={"rca_status": "FALSE_ALARM", "is_real_incident": False, "severity": "NONE"}
    )
    prop = generate_remediation(l1)
    assert prop.applied is False
    assert prop.status == "NOT_APPLIED"
    assert prop.action_type == "NO_OP"
    assert prop.safety_linter == "PASS"


def test_l2_hard_gate_emits_gather_evidence_on_inconclusive() -> None:
    l1 = _load_mock_l1().model_copy(
        update={
            "rca_status": "INCONCLUSIVE",
            "confidence_level": "INCONCLUSIVE",
            "missing_evidence_and_limitations": ["Missing worker logs for 02:00-02:15Z"],
        }
    )
    prop = generate_remediation(l1)
    assert prop.applied is False
    assert prop.status == "NOT_APPLIED"
    assert prop.action_type == "GATHER_EVIDENCE"
    assert "Missing worker logs" in prop.proposed_change
    assert prop.safety_linter == "PASS"


def test_l2_diagnosed_schema_proposal_and_sql_validator(tmp_path: Path) -> None:
    from demo_platform.init_platform import init_demo_platform

    platform_dir = init_demo_platform(tmp_path / "demo_platform")
    l1 = _load_mock_l1()
    pkg = build_approval_package(l1, platform_dir=platform_dir, include_level2=True)
    rem = pkg.remediation_recommendation
    assert rem is not None
    assert rem.applied is False
    assert rem.status == "NOT_APPLIED"
    assert rem.action_type == "CODE_PATCH"
    assert rem.rollback_plan.strip() != ""
    assert pkg.human_approval_gate.auto_execute_on_approve is False
    assert "safety_linter" in rem.validator_results
    assert rem.validator_results["safety_linter"]["status"] == "PASS"


def test_sql_readonly_validator_blocks_writes_and_runs_explain(tmp_path: Path) -> None:
    from demo_platform.init_platform import init_demo_platform

    platform_dir = init_demo_platform(tmp_path / "demo_platform")
    db_path = platform_dir / "db" / "warehouse.db"

    ok = validate_sql_readonly("SELECT order_id, total_amt FROM raw_orders WHERE status != 'CANCELLED'", db_path=db_path)
    assert ok["status"] == "PASS"
    assert len(ok["explain_plan"]) >= 1

    bad = validate_sql_readonly("DROP TABLE raw_orders;", db_path=db_path)
    assert bad["status"] == "FAIL"


def test_python_dag_validator_detects_cycles_and_syntax_errors() -> None:
    good = validate_python_dag('DAG_EDGES = [("a", "b"), ("b", "c")]\n')
    assert good["status"] == "PASS" and good["dag_acyclic"] is True

    cyclic = validate_python_dag('DAG_EDGES = [("a", "b"), ("b", "a")]\n')
    assert cyclic["status"] == "FAIL" and cyclic["dag_acyclic"] is False

    syntax_err = validate_python_dag("def broken(:\n  pass\n")
    assert syntax_err["status"] == "FAIL"


def test_yaml_and_iam_validators() -> None:
    good_yaml = validate_yaml_config("pipeline: orders\nregion: us-central1\n")
    assert good_yaml["status"] == "PASS"

    bad_k8s = validate_yaml_config(
        "apiVersion: apps/v1\nkind: Deployment\nspec:\n  template:\n    spec:\n      containers:\n        - name: w\n          resources:\n            limits:\n              memory: 256INVALID\n"
    )
    assert bad_k8s["status"] == "FAIL"

    good_iam = validate_iam_policy('{"bindings": [{"role": "roles/bigquery.dataViewer", "resource": "dataset:raw"}]}')
    assert good_iam["status"] == "PASS"

    bad_iam = validate_iam_policy('{"bindings": [{"role": "roles/owner", "resource": "*"}]}')
    assert bad_iam["status"] == "FAIL"


def test_safety_linter_blocks_destructive_and_unverified_targets() -> None:
    l1 = _load_mock_l1()
    destructive = RemediationProposal(
        action_type="CODE_PATCH",
        target_component="sql/orders_transform.sql",
        proposed_change="DROP TABLE raw_orders; rm -rf /tmp/data --force",
        justification="bad",
        validation_approach="none",
        rollback_plan="",
    )
    res = lint_safety(destructive, l1)
    assert res["status"] == "FAIL"
    assert any("SQL_DROP" in e for e in res["errors"])
    assert any("rollback_plan" in e for e in res["errors"])

    unknown_target = RemediationProposal(
        action_type="CONFIG_CHANGE",
        target_component="nonexistent_service_xyz.yaml",
        proposed_change="timeout: 60",
        justification="test",
        validation_approach="yaml lint",
        rollback_plan="revert git commit",
    )
    res2 = lint_safety(unknown_target, l1)
    assert res2["status"] == "FAIL"
    assert any("not found in Level1Result metadata" in e for e in res2["errors"])
