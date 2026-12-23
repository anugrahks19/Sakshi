"""Stage 1 Deterministic Citation & Arithmetic Verifier (zero extra LLM tokens).

Validates every ClaimWithEvidence strictly against the immutable Redacted EvidenceLedger:
- Every cited EV-* ID must exist in the ledger.
- Normalized ISO-8601 UTC timestamps (±1s tolerance), >=7-char Git SHA prefixes, normalized path slashes.
- Derived arithmetic claims `(raw_value, derived_value, formula)` verified via a strict AST-only
  arithmetic evaluator (NEVER eval()).
- Strips unverified/fabricated claims, increments `unverified_claims_stripped` (Hallucination
  Interception counter), and demotes them to `demoted_assumptions`.
"""

from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from sakshi.contracts import ClaimWithEvidence
from sakshi.ledger.evidence_ledger import EvidenceLedger

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_GIT_SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\b")
_PATH_RE = re.compile(r"\b[A-Za-z0-9_.-]+(?:[/\\][A-Za-z0-9_.-]+)+\b")


def safe_eval_arithmetic(formula: str) -> float:
    """Strictly AST-based arithmetic-only evaluator. Rejects names, calls, imports, attributes."""
    tree = ast.parse(formula.strip(), mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("Exponent too large in arithmetic formula.")
            return float(_ALLOWED_BINOPS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARYOPS:
            return float(_ALLOWED_UNARYOPS[type(node.op)](_eval(node.operand)))
        raise ValueError(f"Disallowed AST node in formula: {type(node).__name__}")

    return _eval(tree)


def _parse_ts_epoch(ts: str) -> float | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return None


def _timestamps_match(claim_ts: str, ledger_text: str, tolerance_sec: float = 1.0) -> bool:
    c_epoch = _parse_ts_epoch(claim_ts)
    if c_epoch is None:
        return False
    for m in _ISO_TS_RE.findall(ledger_text):
        l_epoch = _parse_ts_epoch(m)
        if l_epoch is not None and abs(l_epoch - c_epoch) <= tolerance_sec:
            return True
    return False


def _normalize_slashes(text: str) -> str:
    return text.replace("\\", "/")


@dataclass
class Stage1Report:
    status: Literal["PASS", "PARTIAL", "FAIL"]
    verified_claims: list[ClaimWithEvidence] = field(default_factory=list)
    demoted_assumptions: list[str] = field(default_factory=list)
    unverified_claims_stripped: int = 0
    issues: list[str] = field(default_factory=list)


def verify_stage1(claims: list[ClaimWithEvidence], ledger: EvidenceLedger) -> Stage1Report:
    """Mechanically verify every claim's EV-* citations, SHAs, UTC timestamps, paths, and AST math."""
    verified: list[ClaimWithEvidence] = []
    demoted: list[str] = []
    issues: list[str] = []
    stripped = 0

    for claim in claims:
        if not claim.evidence_ids:
            stripped += 1
            issues.append(f"Claim missing evidence_ids: '{claim.claim[:80]}'")
            demoted.append(f"[Demoted - uncited] {claim.claim}")
            continue

        missing_ids = [eid for eid in claim.evidence_ids if not ledger.exists(eid)]
        if missing_ids:
            stripped += 1
            issues.append(f"Fabricated/missing evidence_ids {missing_ids} in claim '{claim.claim[:80]}'")
            demoted.append(f"[Demoted - missing {missing_ids}] {claim.claim}")
            continue

        # Re-hydrate cited redacted spans
        combined_text = "\n".join(ledger.get(eid).redacted_text for eid in claim.evidence_ids if ledger.get(eid))
        norm_combined = _normalize_slashes(combined_text).lower()

        claim_ok = True

        # 1. Check any Git SHAs (>=7 hex chars) cited in the claim exist as prefix in ledger
        for sha in _GIT_SHA_RE.findall(claim.claim):
            if sha.isdigit():
                continue  # pure numeric IDs aren't git SHAs
            if sha.lower() not in norm_combined:
                claim_ok = False
                issues.append(f"Unverified Git SHA '{sha}' in claim '{claim.claim[:80]}'")
                break

        # 2. Check normalized UTC timestamps (±1s)
        if claim_ok:
            for ts in _ISO_TS_RE.findall(claim.claim):
                if not _timestamps_match(ts, combined_text, tolerance_sec=1.0):
                    claim_ok = False
                    issues.append(f"Unverified UTC timestamp '{ts}' in claim '{claim.claim[:80]}'")
                    break

        # 3. Check normalized file paths mentioned in claim
        if claim_ok:
            for path_str in _PATH_RE.findall(claim.claim):
                norm_p = _normalize_slashes(path_str).lower()
                if norm_p.startswith("http"):
                    continue
                if norm_p not in norm_combined and norm_p.split("/")[-1] not in norm_combined:
                    claim_ok = False
                    issues.append(f"Unverified path '{path_str}' in claim '{claim.claim[:80]}'")
                    break

        # 4. Verify derived math via strict AST arithmetic evaluator
        if claim_ok and claim.formula is not None and claim.derived_value is not None:
            try:
                computed = safe_eval_arithmetic(claim.formula)
                if abs(computed - float(claim.derived_value)) > 1e-3:
                    claim_ok = False
                    issues.append(
                        f"Arithmetic mismatch: formula '{claim.formula}' = {computed}, claimed {claim.derived_value}"
                    )
            except Exception as exc:
                claim_ok = False
                issues.append(f"Invalid/unsafe formula '{claim.formula}': {exc}")

        if claim_ok:
            verified.append(claim)
        else:
            stripped += 1
            demoted.append(f"[Demoted - failed Stage1 verification] {claim.claim}")

    if not claims:
        status: Literal["PASS", "PARTIAL", "FAIL"] = "PASS"
    elif stripped == 0:
        status = "PASS"
    elif verified:
        status = "PARTIAL"
    else:
        status = "FAIL"

    return Stage1Report(
        status=status,
        verified_claims=verified,
        demoted_assumptions=demoted,
        unverified_claims_stripped=stripped,
        issues=issues,
    )
