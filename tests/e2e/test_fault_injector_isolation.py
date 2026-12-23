"""E2E isolation & integrity tests for fault_injector/ and demo_platform/."""

from __future__ import annotations

import json
from pathlib import Path

from demo_platform.init_platform import init_demo_platform
from fault_injector.inject import inject_all
from fault_injector.scenarios import SCENARIOS

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_zero_fault_injector_imports_inside_src_sakshi() -> None:
    sakshi_src = REPO_ROOT / "src" / "sakshi"
    for py_file in sakshi_src.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8", errors="replace")
        assert "fault_injector" not in text, f"Forbidden import/reference to fault_injector in {py_file}"


def test_zero_sakshi_imports_inside_fault_injector() -> None:
    fi_dir = REPO_ROOT / "fault_injector"
    for py_file in fi_dir.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8", errors="replace")
        assert "from sakshi" not in text and "import sakshi" not in text, (
            f"fault_injector must be decoupled from src/sakshi: {py_file}"
        )


def test_all_14_scenarios_emit_clean_ground_truth_free_bundles(tmp_path: Path) -> None:
    assert len(SCENARIOS) == 14
    paths = inject_all(tmp_path / "bundles")
    assert len(paths) == 14

    for sid, bundle_file in paths.items():
        assert bundle_file.exists(), f"Missing bundle for {sid}"
        raw = bundle_file.read_text(encoding="utf-8")
        assert "eval_expected" not in raw, f"Ground-truth leaked into emitted bundle {sid}"
        data = json.loads(raw)
        assert "incident_id" in data and "alerts" in data


def test_demo_platform_initializes_cleanly_with_ro_sqlite(tmp_path: Path) -> None:
    import sqlite3

    pdir = init_demo_platform(tmp_path / "demo_platform")
    db_path = pdir / "db" / "warehouse.db"
    assert db_path.exists()
    assert (pdir / "logs" / "orders_transform.jsonl").exists()
    assert (pdir / "metrics" / "kpi_timeseries.json").exists()
    assert (pdir / "repo" / ".git").exists()
    assert (pdir / "past_incidents" / "tickets.jsonl").exists()

    # Verify read-only SQLite connection blocks writes
    conn = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        conn.execute("PRAGMA query_only = ON;")
        rows = conn.execute("SELECT COUNT(*) FROM raw_orders").fetchone()
        assert rows[0] == 60
        blocked = False
        try:
            conn.execute("DELETE FROM raw_orders")
        except sqlite3.OperationalError:
            blocked = True
        assert blocked is True
    finally:
        conn.close()
