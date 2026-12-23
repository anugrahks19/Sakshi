"""Tests for OS/DB read-only enforcement, git flag-injection blocking, and 8KB cap."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from sakshi.contracts import SecurityViolationError
from sakshi.ledger.evidence_ledger import EvidenceLedger
from sakshi.ledger.trace_logger import TraceLogger
from sakshi.security.injection_firewall import InjectionFirewall
from sakshi.security.ro_broker import ReadOnlyBroker
from sakshi.security.scrubber import TelemetrySafeScrubber


def _make_broker(tmp_path: Path) -> tuple[ReadOnlyBroker, Path]:
    db_dir = tmp_path / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "warehouse.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE orders (id INT, amount REAL)")
    conn.execute("INSERT INTO orders VALUES (1, 99.5)")
    conn.commit()
    conn.close()

    trace_path = tmp_path / "trace.jsonl"
    broker = ReadOnlyBroker(
        platform_dir=tmp_path,
        scrubber=TelemetrySafeScrubber(),
        firewall=InjectionFirewall(),
        ledger=EvidenceLedger(),
        trace=TraceLogger(trace_path),
    )
    return broker, trace_path


def test_blocks_disallowed_mutations_and_logs_violation(tmp_path: Path) -> None:
    broker, trace_path = _make_broker(tmp_path)
    for verb in ("write_file", "restart_service", "commit_patch", "delete_table", "alter_permissions"):
        with pytest.raises(SecurityViolationError):
            broker.attempt_action(verb, target="orders")

    assert broker.security_violations_blocked == 5
    lines = trace_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 5
    assert all("SECURITY_VIOLATION" in json.loads(ln)["flags"] for ln in lines)


def test_sqlite_readonly_allows_select_and_blocks_writes(tmp_path: Path) -> None:
    broker, _ = _make_broker(tmp_path)
    rows = broker.execute_readonly_sql("db/warehouse.db", "SELECT id, amount FROM orders")
    assert rows == [{"id": 1, "amount": 99.5}]

    for bad_sql in (
        "INSERT INTO orders VALUES (2, 10.0)",
        "DELETE FROM orders",
        "DROP TABLE orders",
        "UPDATE orders SET amount = 0",
        "PRAGMA writable_schema = ON",
    ):
        with pytest.raises(SecurityViolationError):
            broker.execute_readonly_sql("db/warehouse.db", bad_sql)


def test_blocks_git_flag_injection_and_path_traversal(tmp_path: Path) -> None:
    broker, _ = _make_broker(tmp_path)
    with pytest.raises(SecurityViolationError):
        broker.git_log_diff(ref="--upload-pack=touch /tmp/pwned")
    with pytest.raises(SecurityViolationError):
        broker.git_log_diff(ref="HEAD~1..HEAD", path="-rf")
    with pytest.raises(SecurityViolationError):
        broker.read_config("../../etc/passwd")


def test_payload_capped_at_8kb(tmp_path: Path) -> None:
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"service": "svc", "level": "ERROR", "message": f"unique_err_{chr(65 + (i % 26)) * 20}_{'X' * 900}"})
        for i in range(15)
    ]
    (logs_dir / "svc.jsonl").write_text("\n".join(lines), encoding="utf-8")
    broker, _ = _make_broker(tmp_path)
    res = broker.query_logs("svc")
    assert res["data"].get("_truncated") is True
