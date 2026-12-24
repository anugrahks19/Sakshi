"""Transactional Hard Human-in-the-Loop (HITL) Approval Gate (v2.2).

Uses a dedicated SQLite transactional ledger (`outputs/<incident_id>/hitl_decisions.db`)
with `BEGIN IMMEDIATE` serialization, monotonic version tracking, idempotency-key support,
and atomic `os.replace()` snapshot sync to `incident_state.json` (preserving Track A
`WorkflowState` keys!) and `approval_package.json`.

Guarantees:
  - Zero lost audit receipts under multi-threaded or multi-process concurrency (Finding #1).
  - Terminal REJECTED state: a rejected package cannot be approved without explicit reopen (Finding #10).
  - APPROVE writes an immutable SHA-256 audit receipt ONLY — NEVER executes changes (FAQ Q55).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from sakshi.contracts import ApprovalPackage, HumanApprovalGate

DecisionAction = Literal["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"]

_LOCKS_GUARD = threading.Lock()
_INCIDENT_LOCKS: dict[str, threading.Lock] = {}


def _lock_for(incident_dir: Path) -> threading.Lock:
    key = str(incident_dir.resolve())
    with _LOCKS_GUARD:
        lock = _INCIDENT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _INCIDENT_LOCKS[key] = lock
        return lock


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_json(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def state_path_for(output_dir: Path, incident_id: str) -> Path:
    return Path(output_dir) / incident_id / "incident_state.json"


def _db_path_for(output_dir: Path, incident_id: str) -> Path:
    return Path(output_dir) / incident_id / "hitl_decisions.db"


def _init_hitl_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS gate_state (
            incident_id TEXT PRIMARY KEY,
            current_status TEXT NOT NULL,
            version INTEGER NOT NULL,
            last_operator_note TEXT,
            last_audit_receipt_sha256 TEXT,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS decision_receipts (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            action TEXT NOT NULL,
            new_status TEXT NOT NULL,
            operator_id TEXT NOT NULL,
            operator_note TEXT NOT NULL,
            decided_at_utc TEXT NOT NULL,
            package_sha256 TEXT NOT NULL,
            audit_receipt_sha256 TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            version INTEGER NOT NULL
        );
        """
    )


def load_incident_state(state_path: Path) -> dict[str, Any]:
    path = Path(state_path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_incident_state(state_path: Path, state: dict[str, Any]) -> Path:
    path = Path(state_path)
    _atomic_write_text(path, json.dumps(state, indent=2, default=str))
    return path


def apply_hitl_decision(
    package: ApprovalPackage,
    action: DecisionAction,
    output_dir: Path,
    operator_id: str = "oncall-engineer",
    operator_note: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    expected_version: Optional[int] = None,
    reopen: bool = False,
) -> tuple[ApprovalPackage, dict[str, Any]]:
    """Transactionally record a human decision at the Hard HITL Gate without executing any change."""
    if action not in {"APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"}:
        raise ValueError(f"Unsupported HITL action: {action}")

    status_map = {
        "APPROVE": "APPROVED",
        "REJECT": "REJECTED",
        "REQUEST_MORE_INVESTIGATION": "MORE_INVESTIGATION_REQUESTED",
    }
    new_status = status_map[action]
    incident_id = package.level1.incident_id
    inc_dir = Path(output_dir) / incident_id
    inc_dir.mkdir(parents=True, exist_ok=True)
    db_path = _db_path_for(output_dir, incident_id)
    sp = state_path_for(output_dir, incident_id)
    pkg_json_path = inc_dir / "approval_package.json"

    with _lock_for(inc_dir):
        conn = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA busy_timeout = 30000;")
            _init_hitl_db(conn)
            conn.execute("BEGIN IMMEDIATE;")

            # Check idempotency key first
            if idempotency_key:
                existing = conn.execute(
                    "SELECT action, new_status, operator_id, operator_note, decided_at_utc, package_sha256, audit_receipt_sha256, version "
                    "FROM decision_receipts WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                if existing is not None:
                    conn.execute("COMMIT;")
                    receipt = {
                        "incident_id": incident_id,
                        "action": existing[0],
                        "new_status": existing[1],
                        "operator_id": existing[2],
                        "operator_note": existing[3],
                        "decided_at_utc": existing[4],
                        "package_sha256": existing[5],
                        "audit_receipt_sha256": existing[6],
                        "version": existing[7],
                        "auto_execute_on_approve": False,
                        "execution_performed": False,
                        "idempotent_replay": True,
                    }
                    gate = HumanApprovalGate(
                        status=existing[1],
                        allowed_actions=["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"],
                        auto_execute_on_approve=False,
                        operator_note=existing[3] or None,
                        audit_receipt_sha256=existing[6],
                    )
                    return package.model_copy(update={"human_approval_gate": gate}), receipt

            row = conn.execute(
                "SELECT current_status, version FROM gate_state WHERE incident_id = ?",
                (incident_id,),
            ).fetchone()
            current_status = row[0] if row else package.human_approval_gate.status
            current_version = int(row[1]) if row else 0

            if expected_version is not None and expected_version != current_version:
                conn.execute("ROLLBACK;")
                raise ValueError(
                    f"Stale gate version: expected {expected_version}, current is {current_version}"
                )

            # Enforce terminal REJECTED transition policy (Finding #10):
            # A previously rejected package cannot transition directly to APPROVED without reopen=True
            if current_status == "REJECTED" and action == "APPROVE" and not reopen:
                conn.execute("ROLLBACK;")
                raise ValueError(
                    "Rejected package cannot be approved without an explicit reopen or new proposal version"
                )

            decided_at = _utc_now()
            next_version = current_version + 1
            package_hash = _sha256_json(package.model_dump(mode="json"))
            receipt_payload = {
                "incident_id": incident_id,
                "action": action,
                "new_status": new_status,
                "operator_id": operator_id,
                "operator_note": operator_note or "",
                "decided_at_utc": decided_at,
                "package_sha256": package_hash,
                "version": next_version,
                "auto_execute_on_approve": False,
                "execution_performed": False,
            }
            receipt_sha256 = _sha256_json(receipt_payload)

            conn.execute(
                """
                INSERT INTO decision_receipts
                    (incident_id, action, new_status, operator_id, operator_note, decided_at_utc,
                     package_sha256, audit_receipt_sha256, idempotency_key, version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    action,
                    new_status,
                    operator_id,
                    operator_note or "",
                    decided_at,
                    package_hash,
                    receipt_sha256,
                    idempotency_key,
                    next_version,
                ),
            )
            conn.execute(
                """
                INSERT INTO gate_state
                    (incident_id, current_status, version, last_operator_note, last_audit_receipt_sha256, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(incident_id) DO UPDATE SET
                    current_status = excluded.current_status,
                    version = excluded.version,
                    last_operator_note = excluded.last_operator_note,
                    last_audit_receipt_sha256 = excluded.last_audit_receipt_sha256,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (incident_id, new_status, next_version, operator_note or "", receipt_sha256, decided_at),
            )

            all_rows = conn.execute(
                "SELECT action, new_status, operator_id, operator_note, decided_at_utc, package_sha256, audit_receipt_sha256, version "
                "FROM decision_receipts WHERE incident_id = ? ORDER BY seq ASC",
                (incident_id,),
            ).fetchall()
            conn.execute("COMMIT;")
        finally:
            conn.close()

        history = [
            {
                "incident_id": incident_id,
                "action": r[0],
                "new_status": r[1],
                "operator_id": r[2],
                "operator_note": r[3],
                "decided_at_utc": r[4],
                "package_sha256": r[5],
                "audit_receipt_sha256": r[6],
                "version": r[7],
                "auto_execute_on_approve": False,
                "execution_performed": False,
            }
            for r in all_rows
        ]

        updated_gate = HumanApprovalGate(
            status=new_status,  # type: ignore[arg-type]
            allowed_actions=["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"],
            auto_execute_on_approve=False,
            operator_note=operator_note,
            audit_receipt_sha256=receipt_sha256,
        )
        updated_pkg = package.model_copy(update={"human_approval_gate": updated_gate})

        # Merge HITL snapshot into incident_state.json atomically (preserving Track A WorkflowState keys)
        existing_state: dict[str, Any] = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
        existing_state.update(
            {
                "incident_id": incident_id,
                "current_gate_status": new_status,
                "gate_version": next_version,
                "last_operator_note": operator_note,
                "last_audit_receipt_sha256": receipt_sha256,
                "auto_execute_on_approve": False,
                "hitl_history": history,
            }
        )
        _atomic_write_text(sp, json.dumps(existing_state, indent=2, default=str))
        _atomic_write_text(pkg_json_path, updated_pkg.model_dump_json(indent=2))

        return updated_pkg, {**receipt_payload, "audit_receipt_sha256": receipt_sha256}
