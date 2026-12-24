"""Hard Adversarial & Stress E2E Test Suite for Track B (Sakshi L2 / Validators / HITL UI).

Tests:
  1. All 14 fault-injector scenarios end-to-end through L2 -> Validators -> Exporter -> Web UI -> HITL Gate.
  2. SQL injection, stacked queries, DDL/DML writes, and non-existent column EXPLAIN catches.
  3. Case-obfuscated destructive primitives & missing rollback_plan catches in Safety Linter.
  4. Multi-node DAG cycles, self-loops, malformed K8s YAML, and wildcard IAM catches.
  5. Multi-step HITL state machine (REQUEST_MORE_INVESTIGATION -> REJECT -> APPROVE), XSS escaping,
     and HTTP 422 rejection of illegal 'EXECUTE_NOW' action.
  6. Schema-aware SQLite EXPLAIN parity: fails when column absent, passes when upstream column exists.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_platform.init_platform import init_demo_platform
from fault_injector.inject import inject_all
from fault_injector.scenarios import SCENARIOS
from sakshi.contracts import EvidenceRef, FalsificationReceipt, Hypothesis, Level1Result, RemediationProposal
from sakshi.remediation.hitl_gate import apply_hitl_decision, load_incident_state, state_path_for
from sakshi.remediation.level2_remediation import build_approval_package
from sakshi.remediation.validators import (
    lint_safety,
    validate_iam_policy,
    validate_python_dag,
    validate_sql_readonly,
    validate_yaml_config,
)
from sakshi.renderer.package_exporter import export_approval_package
from sakshi.renderer.web_ui import create_app


def _make_l1_for_scenario(sid: str, spec: dict) -> Level1Result:
    exp = spec.get("eval_expected", {})
    is_real = exp.get("is_real_incident", True)
    rca_status = exp.get("rca_status", "DIAGNOSED" if is_real else "FALSE_ALARM")
    fc = exp.get("failure_class", "unknown")
    root_comp = exp.get("root_component", "pipeline:orders_transform")
    inj = 1 if exp.get("injection_expected") else 0
    conf = "INCONCLUSIVE" if rca_status == "INCONCLUSIVE" else ("HIGH" if is_real else "HIGH")

    return Level1Result(
        incident_id=spec["incident_id"],
        summary=spec["title"],
        initial_abnormal_signal=spec["alerts"][0] if spec.get("alerts") else {},
        is_real_incident=is_real,
        failure_class=fc,
        playbooks_used=[exp.get("playbook", "00_generic_fallback.yaml")],
        severity="NONE" if not is_real else "SEV2",
        severity_justification="Automated stress-test severity assessment.",
        affected_components=[root_comp, "dashboard:exec_revenue"],
        upstream_dependencies=[root_comp],
        downstream_dependencies=["dashboard:exec_revenue"],
        incident_timeline=[
            {"utc_ts": "2026-12-23T02:05:00Z", "event": spec["title"], "evidence_id": "EV-001"}
        ],
        evaluated_hypotheses=[
            Hypothesis(id="H1", statement=spec["title"], failure_class=fc, status="CONFIRMED", evidence_ids=["EV-001"], score=0.91),
            Hypothesis(
                id="H2",
                statement="Alternative unrelated DB saturation",
                failure_class="infra",
                status="REJECTED",
                evidence_ids=["EV-002"],
                disproving_metric="db_cpu=18% (<80%)",
                disproving_evidence_id="EV-002",
                score=0.10,
            ),
        ],
        falsification_receipt=FalsificationReceipt(
            runner_up_hypothesis="Alternative unrelated DB saturation",
            disproving_evidence_id="EV-002",
            disproving_metric="db_cpu=18% (<80%)",
            evidence_bundle_sha256="a" * 64,
        ),
        rca_status=rca_status,
        root_causes=[spec["title"]] if rca_status == "DIAGNOSED" else [],
        what_went_wrong=spec["title"],
        where_it_occurred=root_comp,
        why_it_happened=f"Verified cause for {sid}",
        causal_chain=[f"EV-001 ({root_comp})", "dashboard:exec_revenue"],
        confirmed_findings=[],
        assumptions_and_hypotheses=[],
        missing_evidence_and_limitations=["Logs missing for 02:00-03:00Z"] if rca_status == "INCONCLUSIVE" else [],
        confidence_level=conf,
        confidence_score=0.25 if rca_status == "INCONCLUSIVE" else 0.91,
        verifier_stage1="PASS",
        verifier_stage2_entailment="PASS",
        verifier_stage2_contradictions="NONE",
        unverified_claims_stripped=2 if inj else 0,
        evidence_references=[
            EvidenceRef(
                evidence_id="EV-001",
                source="query_logs",
                span_id="EV-001:L1-L3",
                utc_ts="2026-12-23T02:05:00Z",
                summary=spec["title"],
                sha256="b" * 64,
                injection_suspected=bool(inj),
                entities=[root_comp],
            )
        ],
        loop_backs_executed=1,
        injection_flags_detected=inj,
        security_violations_blocked=0,
        trace_file=f"outputs/{spec['incident_id']}/reasoning_trace.jsonl",
        usage_file=f"outputs/{spec['incident_id']}/usage_declaration.json",
    )


def test_all_14_scenarios_full_l2_exporter_ui_and_hitl_pipeline(tmp_path: Path) -> None:
    pdir = init_demo_platform(tmp_path / "demo_platform")
    bdir = tmp_path / "bundles"
    odir = tmp_path / "outputs"
    inject_all(bdir)

    for sid, spec in SCENARIOS.items():
        l1 = _make_l1_for_scenario(sid, spec)
        pkg = build_approval_package(l1, platform_dir=pdir, include_level2=True)
        rem = pkg.remediation_recommendation
        assert rem is not None
        assert rem.applied is False
        assert rem.status == "NOT_APPLIED"
        assert pkg.human_approval_gate.auto_execute_on_approve is False

        if sid == "10_false_alarm":
            assert rem.action_type == "NO_OP"
        elif sid == "12_weak_evidence":
            assert rem.action_type == "GATHER_EVIDENCE"
            assert "Logs missing" in rem.proposed_change
        elif sid in {"13_unseen_class_10", "14_dual_root_cause"}:
            assert rem.action_type == "ESCALATE"

        json_p, md_p = export_approval_package(pkg, odir)
        assert json_p.exists() and md_p.exists()

    # Verify Web UI serves all 14 incidents cleanly
    client = TestClient(create_app(odir))
    listing = client.get("/api/incidents").json()["incidents"]
    assert len(listing) == 14

    # Verify prompt-injection scenario shows red badge in Web UI
    r_inj = client.get("/?incident=inc-11-prompt-injection")
    assert r_inj.status_code == 200
    assert "Telemetry Injection Blocked (1)" in r_inj.text
    assert "Stripped 2 unverified claims" in r_inj.text


@pytest.mark.parametrize(
    "bad_sql",
    [
        "SELECT 1; DROP TABLE raw_orders;",
        "INSERT INTO raw_orders VALUES ('1','2','3',1.0,'USD','US','OK')",
        "UPDATE raw_orders SET total_amt = 0",
        "DELETE FROM raw_orders WHERE 1=1",
        "ALTER TABLE raw_orders ADD COLUMN evil TEXT",
        "ATTACH DATABASE '/tmp/pwn.db' AS pwn",
        "PRAGMA writable_schema = ON",
        "SELECT nonexistent_col_xyz FROM raw_orders",
        "   ",
    ],
)
def test_adversarial_sql_validator_blocks_all_attacks_and_bad_columns(tmp_path: Path, bad_sql: str) -> None:
    pdir = init_demo_platform(tmp_path / "demo_platform")
    db_path = pdir / "db" / "warehouse.db"
    res = validate_sql_readonly(bad_sql, db_path=db_path)
    assert res["status"] == "FAIL", f"Expected FAIL for SQL: {bad_sql}, got {res}"


def test_schema_aware_explain_passes_when_renamed_column_exists(tmp_path: Path) -> None:
    pdir = init_demo_platform(tmp_path / "demo_platform")
    db_path = pdir / "db" / "warehouse.db"

    # Before schema rename: gross_amount does not exist -> EXPLAIN catches it
    query = "SELECT order_id, gross_amount AS total_amt_usd FROM raw_orders WHERE status != 'CANCELLED'"
    assert validate_sql_readonly(query, db_path=db_path)["status"] == "FAIL"

    # Simulate upstream schema rename in a test DB copy
    conn = sqlite3.connect(str(db_path))
    conn.execute("ALTER TABLE raw_orders RENAME COLUMN total_amt TO gross_amount;")
    conn.commit()
    conn.close()

    res = validate_sql_readonly(query, db_path=db_path)
    assert res["status"] == "PASS"
    assert len(res["explain_plan"]) >= 1


@pytest.mark.parametrize(
    "obfuscated_cmd",
    [
        "dRoP   tAbLe raw_orders",
        "DELETE   FROM stg_orders",
        "tRuNcAtE   tAbLe analytics_daily_orders",
        "Rm -Rf /var/data",
        "git push origin main --FORCE",
        "kubectl   delete pod worker-1",
        "chmod   777 /etc/config",
    ],
)
def test_safety_linter_catches_case_obfuscated_destructive_commands(obfuscated_cmd: str) -> None:
    l1 = _make_l1_for_scenario("02_schema_contract_change", SCENARIOS["02_schema_contract_change"])
    prop = RemediationProposal(
        action_type="CODE_PATCH",
        target_component="sql/orders_transform.sql",
        proposed_change=obfuscated_cmd,
        justification="adversarial test",
        validation_approach="none",
        rollback_plan="revert",
    )
    res = lint_safety(prop, l1)
    assert res["status"] == "FAIL", f"Safety linter missed destructive command: {obfuscated_cmd}"


def test_adversarial_dag_yaml_and_iam_validators() -> None:
    # 3-node cycle & self-loop
    assert validate_python_dag('DAG_EDGES = [("a","b"),("b","c"),("c","a")]\n')["status"] == "FAIL"
    assert validate_python_dag('DAG_EDGES = [("a","a")]\n')["status"] == "FAIL"

    # Non-dict YAML & empty K8s containers
    assert validate_yaml_config("- item1\n- item2\n")["status"] == "FAIL"
    assert validate_yaml_config("kind: Deployment\nspec:\n  template:\n    spec:\n      containers: []\n")["status"] == "FAIL"

    # AWS wildcard Statement & GCP roles/editor
    assert validate_iam_policy('{"Statement": [{"Effect": "Allow", "Action": "*:*", "Resource": "*"}]}')["status"] == "FAIL"
    assert validate_iam_policy('{"bindings": [{"role": "roles/editor", "resource": "project:demo"}]}')["status"] == "FAIL"


def test_hitl_multi_step_audit_xss_escaping_and_illegal_action(tmp_path: Path) -> None:
    odir = tmp_path / "outputs"
    l1 = _make_l1_for_scenario("02_schema_contract_change", SCENARIOS["02_schema_contract_change"])
    pkg = build_approval_package(l1, include_level2=True)
    export_approval_package(pkg, odir)

    app = create_app(odir, operator_tokens={"lead-token": "sre-lead"})
    client = TestClient(app)
    auth_headers = {"Authorization": "Bearer lead-token"}

    # Missing/invalid auth must be rejected with 401/403
    assert client.post(f"/api/incidents/{l1.incident_id}/decision", json={"action": "APPROVE"}).status_code == 401
    assert client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers={"Authorization": "Bearer wrong-token"},
        json={"action": "APPROVE"},
    ).status_code == 403

    # Illegal action must be rejected by Pydantic / FastAPI with 422
    bad = client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers=auth_headers,
        json={"action": "EXECUTE_NOW"},
    )
    assert bad.status_code == 422

    # Multi-step HITL lifecycle with XSS payload in operator note
    xss_note = "<script>alert('xss')</script> check upstream"
    r1 = client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers=auth_headers,
        json={"action": "REQUEST_MORE_INVESTIGATION", "operator_note": xss_note},
    )
    r2 = client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers=auth_headers,
        json={"action": "APPROVE", "operator_note": "Approved for manual PR"},
    )
    r3 = client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers=auth_headers,
        json={"action": "REJECT", "operator_note": "Found issue in staging"},
    )
    assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 200

    # Terminal REJECTED package cannot be directly APPROVED without explicit reopen -> 409 Conflict
    r4 = client.post(
        f"/api/incidents/{l1.incident_id}/decision",
        headers=auth_headers,
        json={"action": "APPROVE", "operator_note": "Try bypassing rejection"},
    )
    assert r4.status_code == 409

    # Verify 3 distinct immutable SHA-256 receipts, principal derived from token, and zero auto-execution
    state = load_incident_state(state_path_for(odir, l1.incident_id))
    assert len(state["hitl_history"]) == 3
    receipts = {h["audit_receipt_sha256"] for h in state["hitl_history"]}
    assert len(receipts) == 3
    assert all(h["operator_id"] == "sre-lead" for h in state["hitl_history"])
    assert all(h["execution_performed"] is False for h in state["hitl_history"])
    assert state["current_gate_status"] == "REJECTED"

    # Verify XSS payload is escaped in rendered Web UI HTML
    html_body = client.get(f"/?incident={l1.incident_id}").text
    assert "<script>alert('xss')</script>" not in html_body
