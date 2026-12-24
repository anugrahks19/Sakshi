"""E2E tests for Dual Exporter, Hard HITL Gate, CLI, and Consent-Integrity Web UI."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from sakshi.cli import main as cli_main
from sakshi.contracts import Level1Result
from sakshi.remediation.hitl_gate import apply_hitl_decision, load_incident_state, state_path_for
from sakshi.remediation.level2_remediation import build_approval_package
from sakshi.renderer.package_exporter import export_approval_package
from sakshi.renderer.web_ui import create_app

FIXTURE_PATH = Path(__file__).resolve().parent / "mock_l1_result.json"


def test_exporter_and_cli_with_mock_l1(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    rc = cli_main(["--stage", "L2", "--mock-l1", str(FIXTURE_PATH), "--out", str(out_dir)])
    assert rc == 0

    inc_dir = out_dir / "inc-02-schema-rename"
    json_file = inc_dir / "approval_package.json"
    md_file = inc_dir / "approval_package.md"
    assert json_file.exists() and md_file.exists()

    data = json.loads(json_file.read_text(encoding="utf-8"))
    assert data["level1"]["incident_id"] == "inc-02-schema-rename"
    assert data["remediation_recommendation"]["applied"] is False
    assert data["remediation_recommendation"]["status"] == "NOT_APPLIED"
    assert data["human_approval_gate"]["auto_execute_on_approve"] is False

    md_text = md_file.read_text(encoding="utf-8")
    assert "Why NOT B?" in md_text
    assert "Telemetry Injection Blocked" in md_text
    assert "Hallucination Interception" in md_text
    assert "NOT_APPLIED" in md_text


def test_hitl_gate_approve_writes_receipt_only_and_never_executes(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    l1 = Level1Result.model_validate_json(FIXTURE_PATH.read_text(encoding="utf-8"))
    pkg = build_approval_package(l1, include_level2=True)
    export_approval_package(pkg, out_dir)

    updated, receipt = apply_hitl_decision(
        pkg, action="APPROVE", output_dir=out_dir, operator_id="sre-lead", operator_note="Looks minimal & safe"
    )
    assert updated.human_approval_gate.status == "APPROVED"
    assert updated.human_approval_gate.auto_execute_on_approve is False
    assert receipt["execution_performed"] is False
    assert len(receipt["audit_receipt_sha256"]) == 64

    state = load_incident_state(state_path_for(out_dir, l1.incident_id))
    assert state["current_gate_status"] == "APPROVED"
    assert state["auto_execute_on_approve"] is False
    assert len(state["hitl_history"]) == 1


def test_web_ui_renders_all_three_judge_hooks_and_handles_decisions(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    l1 = Level1Result.model_validate_json(FIXTURE_PATH.read_text(encoding="utf-8"))
    pkg = build_approval_package(l1, include_level2=True)
    export_approval_package(pkg, out_dir)

    app = create_app(out_dir, operator_tokens={"test-secret-tok": "sre-1"})
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.text
    assert "Why NOT B?" in body
    assert "Telemetry Injection Blocked" in body
    assert "Hallucination Interception" in body
    assert "NOT_APPLIED" in body

    unauth = client.post(
        "/api/incidents/inc-02-schema-rename/decision",
        json={"action": "APPROVE"},
    )
    assert unauth.status_code == 401

    dec = client.post(
        "/api/incidents/inc-02-schema-rename/decision",
        headers={"Authorization": "Bearer test-secret-tok"},
        json={"action": "REQUEST_MORE_INVESTIGATION", "operator_note": "Check upstream Kafka lag"},
    )
    assert dec.status_code == 200
    payload = dec.json()
    assert payload["status"] == "MORE_INVESTIGATION_REQUESTED"
    assert payload["operator_id"] == "sre-1"
    assert payload["auto_execute_on_approve"] is False
    assert payload["receipt"]["execution_performed"] is False
