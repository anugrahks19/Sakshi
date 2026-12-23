"""Stage 2 Batched Full-Ledger Entailment & Contradiction Verifier.

Catches 'citation laundering' (real EV-* IDs attached to unentailed claims),
timeline causal inversions, and ledger-wide contradictions (e.g., claiming FALSE_ALARM
when pipeline_runs or logs contain active failures).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from sakshi.contracts import ClaimWithEvidence
from sakshi.ledger.evidence_ledger import EvidenceLedger

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "were", "have", "has",
    "had", "are", "was", "not", "but", "due", "caused", "error", "failed", "failure",
}


def _content_tokens(text: str) -> set[str]:
    return {
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9_]{3,}", text)
        if tok.lower() not in _STOPWORDS
    }


def _parse_utc(ts: str) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return None


@dataclass
class Stage2Report:
    entailment_status: Literal["PASS", "PARTIAL", "FAIL"]
    contradictions: list[str] = field(default_factory=list)
    unentailed_claims: list[str] = field(default_factory=list)

    @property
    def contradictions_summary(self) -> str:
        return "NONE" if not self.contradictions else "; ".join(self.contradictions)


def verify_stage2(
    claims: list[ClaimWithEvidence],
    timeline: list[dict[str, Any]],
    is_real_incident: bool,
    ledger: EvidenceLedger,
) -> Stage2Report:
    """Run batched lexical entailment + full-ledger contradiction & timeline monotonicity checks."""
    unentailed: list[str] = []
    contradictions: list[str] = []

    # 1. Citation entailment check (guards against citation laundering)
    for claim in claims:
        claim_toks = _content_tokens(claim.claim)
        if not claim_toks:
            continue
        cited_blob = " ".join(
            ledger.get(eid).redacted_text for eid in claim.evidence_ids if ledger.get(eid)
        )
        cited_toks = _content_tokens(cited_blob)
        overlap = len(claim_toks & cited_toks) / max(1, len(claim_toks))
        if overlap < 0.25:
            unentailed.append(f"Low entailment ({overlap:.2f}) for claim: '{claim.claim[:80]}'")

    # 2. Timeline monotonicity check
    prev_ts: float | None = None
    for item in timeline:
        curr_ts = _parse_utc(str(item.get("utc_ts", "")))
        if curr_ts is not None and prev_ts is not None and curr_ts + 1.0 < prev_ts:
            contradictions.append(
                f"Timeline inversion detected at '{item.get('event', '')}' ({item.get('utc_ts')})"
            )
            break
        if curr_ts is not None:
            prev_ts = curr_ts

    # 3. Full-ledger contradiction check against FALSE_ALARM verdict
    if not is_real_incident:
        for entry in ledger.all_entries():
            if entry.ref.source == "get_pipeline_runs":
                txt = entry.redacted_text.lower()
                if '"status": "failed"' in txt or '"state": "failed"' in txt:
                    contradictions.append(
                        f"FALSE_ALARM contradicted by failed pipeline run in {entry.ref.evidence_id}"
                    )
                    break

    if not claims and not contradictions:
        status: Literal["PASS", "PARTIAL", "FAIL"] = "PASS"
    elif not unentailed and not contradictions:
        status = "PASS"
    elif len(unentailed) < max(1, len(claims)) and not contradictions:
        status = "PARTIAL"
    else:
        status = "FAIL"

    return Stage2Report(
        entailment_status=status,
        contradictions=contradictions,
        unentailed_claims=unentailed,
    )
