"""Tests for Stage 1 deterministic citation/AST verifier, Stage 2 contradiction check, and Ledger masking."""

from __future__ import annotations

import pytest

from sakshi.contracts import ClaimWithEvidence
from sakshi.ledger.evidence_ledger import EvidenceLedger
from sakshi.verifier.stage1_deterministic import safe_eval_arithmetic, verify_stage1
from sakshi.verifier.stage2_entailment import verify_stage2


def test_ast_arithmetic_allows_math_and_blocks_code_execution() -> None:
    assert safe_eval_arithmetic("(250 - 100) / 100 * 100") == pytest.approx(150.0)
    assert safe_eval_arithmetic("-5 + 3 * 2") == pytest.approx(1.0)

    for unsafe in (
        "__import__('os').system('echo pwn')",
        "open('/etc/passwd').read()",
        "len([1, 2, 3])",
        "2 ** 10000",
    ):
        with pytest.raises((ValueError, SyntaxError)):
            safe_eval_arithmetic(unsafe)


def test_stage1_verifies_valid_claims_and_strips_hallucinations() -> None:
    ledger = EvidenceLedger()
    ref_git = ledger.record(
        source="git_log_diff",
        content={
            "commits": [
                {
                    "sha": "a1b2c3d4e5f6",
                    "utc_ts": "2026-12-23T01:40:12Z",
                    "file": "sql/orders_transform.sql",
                    "message": "Renamed column total_amt to gross_amount",
                }
            ]
        },
        utc_ts="2026-12-23T01:40:12Z",
    )

    valid_claim = ClaimWithEvidence(
        claim="Commit a1b2c3d at 2026-12-23T01:40:13Z modified sql\\orders_transform.sql renaming total_amt",
        evidence_ids=[ref_git.evidence_id],
        formula="(200 - 100) / 100 * 100",
        raw_value=200.0,
        derived_value=100.0,
    )
    fake_id_claim = ClaimWithEvidence(
        claim="Database crashed due to disk full",
        evidence_ids=["EV-FAKE-999"],
    )
    fake_sha_claim = ClaimWithEvidence(
        claim="Commit deadbeef123 broke orders_transform",
        evidence_ids=[ref_git.evidence_id],
    )
    bad_math_claim = ClaimWithEvidence(
        claim="Latency increased by 500%",
        evidence_ids=[ref_git.evidence_id],
        formula="(200 - 100) / 100 * 100",
        raw_value=200.0,
        derived_value=500.0,
    )

    report = verify_stage1([valid_claim, fake_id_claim, fake_sha_claim, bad_math_claim], ledger)
    assert report.status == "PARTIAL"
    assert len(report.verified_claims) == 1
    assert report.unverified_claims_stripped == 3
    assert len(report.demoted_assumptions) == 3


def test_stage2_catches_laundering_timeline_inversion_and_false_alarm_contradiction() -> None:
    ledger = EvidenceLedger()
    ref_pipe = ledger.record(
        source="get_pipeline_runs",
        content={"runs": [{"pipeline_name": "orders_etl", "status": "FAILED", "error": "ColumnNotFound"}]},
        utc_ts="2026-12-23T02:00:00Z",
    )
    laundered = ClaimWithEvidence(
        claim="Kubernetes ingress TLS certificate expired in eu-west-1",
        evidence_ids=[ref_pipe.evidence_id],
    )
    inverted_timeline = [
        {"utc_ts": "2026-12-23T02:15:00Z", "event": "Alert fired", "evidence_id": ref_pipe.evidence_id},
        {"utc_ts": "2026-12-23T01:40:00Z", "event": "Earlier commit", "evidence_id": ref_pipe.evidence_id},
    ]
    report = verify_stage2([laundered], inverted_timeline, is_real_incident=False, ledger=ledger)
    assert report.entailment_status == "FAIL"
    assert len(report.unentailed_claims) == 1
    assert len(report.contradictions) == 2  # timeline inversion + FALSE_ALARM contradiction


def test_ledger_observation_masking_preserves_index_and_rehydrates_cited() -> None:
    ledger = EvidenceLedger(mask_turn_age=2)
    ref1 = ledger.record(source="query_logs", content={"msg": "turn0-secret-detail"}, utc_ts="2026-12-23T01:00:00Z")
    for _ in range(3):
        ledger.advance_turn()
    ref2 = ledger.record(source="query_metrics", content={"latency": 950}, utc_ts="2026-12-23T01:05:00Z")

    ctx_masked = ledger.render_context_window()
    assert ref1.evidence_id in ctx_masked  # Pinned in Evidence Index
    assert "OBSERVATION_MASKED" in ctx_masked
    assert "turn0-secret-detail" not in ctx_masked
    assert "950" in ctx_masked

    ctx_rehydrated = ledger.render_context_window(cited_ids={ref1.evidence_id})
    assert "turn0-secret-detail" in ctx_rehydrated
    assert ref2.evidence_id in ctx_rehydrated
