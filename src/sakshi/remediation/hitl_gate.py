"""Stateful Hard Human-in-the-Loop (HITL) Approval Gate.

Persists `outputs/<incident_id>/incident_state.json`.
- APPROVE: writes an immutable SHA-256 audit receipt ONLY — NEVER executes changes (FAQ Q55).
- REJECT: records rejection + operator note + audit receipt.
- REQUEST_MORE_INVESTIGATION: persists operator note and can resume Track A `run_level1(...)`.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from sakshi.contracts import ApprovalPackage, HumanApprovalGate

DecisionAction = Literal["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_json(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def state_path_for(output_dir: Path, incident_id: str) -> Path:
    return Path(output_dir) / incident_id / "incident_state.json"


def load_incident_state(state_path: Path) -> dict[str, Any]:
    if not Path(state_path).exists():
        return {}
    return json.loads(Path(state_path).read_text(encoding="utf-8"))


def save_incident_state(state_path: Path, state: dict[str, Any]) -> Path:
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
    return path


def apply_hitl_decision(
    package: ApprovalPackage,
    action: DecisionAction,
    output_dir: Path,
    operator_id: str = "oncall-engineer",
    operator_note: Optional[str] = None,
) -> tuple[ApprovalPackage, dict[str, Any]]:
    """Record a human decision at the Hard HITL Gate without executing any change."""
    if action not in {"APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"}:
        raise ValueError(f"Unsupported HITL action: {action}")

    status_map = {
        "APPROVE": "APPROVED",
        "REJECT": "REJECTED",
        "REQUEST_MORE_INVESTIGATION": "MORE_INVESTIGATION_REQUESTED",
    }
    new_status = status_map[action]
    decided_at = _utc_now()

    package_hash = _sha256_json(package.model_dump(mode="json"))
    receipt_payload = {
        "incident_id": package.level1.incident_id,
        "action": action,
        "new_status": new_status,
        "operator_id": operator_id,
        "operator_note": operator_note or "",
        "decided_at_utc": decided_at,
        "package_sha256": package_hash,
        "auto_execute_on_approve": False,
        "execution_performed": False,
    }
    receipt_sha256 = _sha256_json(receipt_payload)

    updated_gate = HumanApprovalGate(
        status=new_status,  # type: ignore[arg-type]
        allowed_actions=["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"],
        auto_execute_on_approve=False,
        operator_note=operator_note,
        audit_receipt_sha256=receipt_sha256,
    )
    updated_pkg = package.model_copy(update={"human_approval_gate": updated_gate})

    # Persist state & audit history
    sp = state_path_for(output_dir, package.level1.incident_id)
    state = load_incident_state(sp)
    history = list(state.get("hitl_history", []))
    history.append({**receipt_payload, "audit_receipt_sha256": receipt_sha256})
    state.update(
        {
            "incident_id": package.level1.incident_id,
            "current_gate_status": new_status,
            "last_operator_note": operator_note,
            "last_audit_receipt_sha256": receipt_sha256,
            "auto_execute_on_approve": False,
            "hitl_history": history,
        }
    )
    save_incident_state(sp, state)

    # Also update approval_package.json on disk if present
    pkg_json_path = Path(output_dir) / package.level1.incident_id / "approval_package.json"
    pkg_json_path.parent.mkdir(parents=True, exist_ok=True)
    pkg_json_path.write_text(updated_pkg.model_dump_json(indent=2), encoding="utf-8")

    return updated_pkg, {**receipt_payload, "audit_receipt_sha256": receipt_sha256}
