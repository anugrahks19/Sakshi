import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest
from fastapi.testclient import TestClient
from sakshi.contracts import Level1Result, RemediationProposal
from sakshi.remediation import hitl_gate
from sakshi.remediation.level2_remediation import build_approval_package, generate_remediation
from sakshi.remediation.validators import (lint_safety, run_all_validators, validate_sql_readonly,
    validate_python_dag, validate_yaml_config, validate_iam_policy)
from sakshi.renderer.package_exporter import export_approval_package
from sakshi.renderer.web_ui import create_app

FIXTURE = Path.cwd() / 'tests/e2e/mock_l1_result.json'

@pytest.fixture
def l1():
    return Level1Result.model_validate_json(FIXTURE.read_text(encoding='utf-8'))

@pytest.mark.parametrize('sql', ['SELECT 1; DELETE FROM raw_orders',
    'WITH x AS (SELECT 1) DELETE FROM raw_orders', 'PRAGMA query_only=OFF'])
def test_sql_rejects_mutations(sql):
    assert validate_sql_readonly(sql)['status'] == 'FAIL'

def test_missing_database_fails_closed(tmp_path):
    assert validate_sql_readonly('SELECT missing_column FROM missing_table', tmp_path/'missing.db')['status'] == 'FAIL'

@pytest.mark.parametrize('policy', [
    '{"Statement":[{"Action":["*"],"Resource":["*"]}]}',
    '{"Statement":[{"Action":"s3:*","Resource":"arn:aws:s3:::example/*"}]}',
    '{"Statement":[null]}', '[]'])
def test_iam_rejects_unsafe_or_invalid(policy):
    assert validate_iam_policy(policy)['status'] == 'FAIL'

@pytest.mark.parametrize('doc', [
    'kind: Deployment\nspec: null',
    'kind: Deployment\nspec: {template: {spec: {containers: [null]}}}'])
def test_malformed_yaml_returns_fail_without_exception(doc):
    assert validate_yaml_config(doc)['status'] == 'FAIL'

def test_dynamic_dag_edges_fail_closed():
    assert validate_python_dag('DAG_EDGES = make_edges()')['status'] == 'FAIL'

def test_empty_target_rejected(l1):
    p = RemediationProposal(action_type='CODE_PATCH', target_component='', proposed_change='change',
        justification='test', validation_approach='review', rollback_plan='revert')
    assert lint_safety(p, l1)['status'] == 'FAIL'

def test_missing_domain_snippet_fails(l1):
    p = RemediationProposal(action_type='CODE_PATCH', target_component='sql/orders_transform.sql',
        proposed_change='Change the SQL later', justification='test', validation_approach='review', rollback_plan='revert')
    results, status = run_all_validators(p, l1)
    assert status == 'FAIL'

def test_inconclusive_overrides_false_real_flag(l1):
    p = generate_remediation(l1.model_copy(update={'rca_status':'INCONCLUSIVE', 'is_real_incident':False}))
    assert p.action_type == 'GATHER_EVIDENCE'

def test_failed_verifier_cannot_propose_mutation(l1):
    p = generate_remediation(l1.model_copy(update={'verifier_stage2_entailment':'FAIL'}))
    assert p.action_type in {'GATHER_EVIDENCE','NO_OP','ESCALATE'}

def test_concurrent_decisions_preserve_both_receipts(tmp_path, l1, monkeypatch):
    pkg = build_approval_package(l1, include_level2=True)
    original_load, original_save = hitl_gate.load_incident_state, hitl_gate.save_incident_state
    barrier, write_lock = Barrier(2), Lock()
    def synchronized_load(path):
        state = original_load(path)
        barrier.wait(timeout=10)
        return state
    def serialized_save(path, state):
        with write_lock:
            original_save(path, state)
    monkeypatch.setattr(hitl_gate, 'load_incident_state', synchronized_load)
    monkeypatch.setattr(hitl_gate, 'save_incident_state', serialized_save)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(hitl_gate.apply_hitl_decision, pkg, action, tmp_path) for action in ('APPROVE','REJECT')]
        for future in futures:
            future.result(timeout=20)
    state = original_load(hitl_gate.state_path_for(tmp_path, l1.incident_id))
    assert len(state['hitl_history']) == 2

def test_rejected_package_cannot_be_approved_without_reopen(tmp_path, l1):
    pkg = build_approval_package(l1, include_level2=True)
    pkg, _ = hitl_gate.apply_hitl_decision(pkg, 'REJECT', tmp_path)
    with pytest.raises((ValueError, PermissionError)):
        hitl_gate.apply_hitl_decision(pkg, 'APPROVE', tmp_path)

def test_ui_unknown_incident_is_404(tmp_path):
    assert TestClient(create_app(tmp_path)).get('/api/incidents/unknown/json').status_code == 404

def test_decision_requires_authentication(tmp_path, l1):
    pkg = build_approval_package(l1, include_level2=True)
    export_approval_package(pkg, tmp_path)
    response = TestClient(create_app(tmp_path)).post(
        f'/api/incidents/{l1.incident_id}/decision', json={'action': 'APPROVE'})
    assert response.status_code in (401, 403)
