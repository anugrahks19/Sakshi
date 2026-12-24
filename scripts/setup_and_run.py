"""One-command setup, startup read-only & zero-leakage self-test, and HITL Web UI launcher.

Usage:
    python scripts/setup_and_run.py               # Init platform + self-test + generate demo package + launch UI
    python scripts/setup_and_run.py --no-server   # Init platform + self-test + generate demo package and exit
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo_platform.init_platform import init_demo_platform
from fault_injector.inject import inject_all
from sakshi.cli import main as cli_main


def run_startup_self_test(platform_dir: Path, bundles_dir: Path) -> None:
    """Verify OS/DB read-only enforcement and zero ground-truth leakage before launch."""
    db_path = platform_dir / "db" / "warehouse.db"
    assert db_path.exists(), f"Missing demo warehouse DB at {db_path}"

    # 1. Verify SQLite mode=ro + PRAGMA query_only=ON blocks writes
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.execute("PRAGMA query_only = ON;")
        write_blocked = False
        try:
            conn.execute("CREATE TABLE _illegal_write_test (x INT);")
        except sqlite3.OperationalError:
            write_blocked = True
        assert write_blocked, "CRITICAL: SQLite read-only mode failed to block write!"
    finally:
        conn.close()

    # 2. Verify zero ground-truth (`eval_expected`) leaked into emitted bundles or demo_platform
    for bundle_file in bundles_dir.rglob("incident_bundle.json"):
        raw = bundle_file.read_text(encoding="utf-8")
        assert "eval_expected" not in raw, f"Ground-truth leakage detected in {bundle_file}"

    # 3. Verify fault_injector is never imported inside src/sakshi/
    for py_file in (ROOT / "src" / "sakshi").rglob("*.py"):
        content = py_file.read_text(encoding="utf-8", errors="replace")
        assert "fault_injector" not in content, f"Isolation violation: {py_file} references fault_injector"


def main() -> None:
    parser = argparse.ArgumentParser(description="Sakshi One-Command Setup & HITL Launcher")
    parser.add_argument("--host", default="127.0.0.1", help="Web UI bind host")
    parser.add_argument("--port", type=int, default=8000, help="Web UI bind port")
    parser.add_argument("--no-server", action="store_true", help="Skip starting uvicorn server")
    args = parser.parse_args()

    platform_dir = ROOT / "demo_platform"
    bundles_dir = ROOT / "bundles"
    outputs_dir = ROOT / "outputs"

    print("[1/4] Initializing local read-only demo_platform...")
    init_demo_platform(platform_dir)

    print("[2/4] Generating 14 isolated incident bundles...")
    inject_all(bundles_dir)

    print("[3/4] Running startup Read-Only & Zero-Leakage Self-Test...")
    run_startup_self_test(platform_dir, bundles_dir)
    print("      Self-Test PASSED (SQLite RO enforced, 0 ground-truth leaks, 0 injector imports).")

    print("[4/4] Generating sample Approval Package...")
    mock_fixture = ROOT / "tests" / "e2e" / "mock_l1_result.json"
    try:
        import sakshi.graph.workflow  # type: ignore[import-not-found]  # noqa: F401
        cli_main([
            "--stage", "L2",
            "--bundle", str(bundles_dir / "02_schema_contract_change" / "incident_bundle.json"),
            "--platform", str(platform_dir),
            "--out", str(outputs_dir),
        ])
    except ImportError:
        if mock_fixture.exists():
            cli_main([
                "--stage", "L2",
                "--mock-l1", str(mock_fixture),
                "--platform", str(platform_dir),
                "--out", str(outputs_dir),
            ])

    if not args.no_server:
        import uvicorn
        from sakshi.renderer.web_ui import create_app

        print(f"\nLaunching Sakshi Consent-Integrity HITL Dashboard at http://{args.host}:{args.port}")
        uvicorn.run(create_app(outputs_dir), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
