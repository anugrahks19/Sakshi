"""Frozen Day-0 Pydantic v2 Interface Contracts between Track A (Engine) and Track B (L2/UI/Platform).

DO NOT modify this file on feature branches without coordinating a tiny shared PR on `main`.
"""

from __future__ import annotations

from typing import Any, Literal, Optional, Protocol, runtime_checkable
from pydantic import BaseModel, Field


class SecurityViolationError(PermissionError):
    """Raised whenever a write/mutation or disallowed tool operation is attempted."""


class BudgetExceededError(RuntimeError):
    """Raised internally when wall-clock, token, LLM-call, or tool-call caps trip."""


class EvidenceRef(BaseModel):
    """Immutable pointer to a redacted artifact span in the Evidence Ledger."""

    evidence_id: str  # e.g., "EV-GIT-002"
    source: str  # tool name or bundle source
    span_id: str  # e.g., "EV-GIT-002:L1-L12"
    utc_ts: str  # ISO-8601 UTC timestamp
    summary: str
    sha256: str  # SHA-256 of redacted content
    tainted: bool = True
    injection_suspected: bool = False
    entities: list[str] = Field(default_factory=list)
    raw_metrics: dict[str, Any] = Field(default_factory=dict)


class Hypothesis(BaseModel):
    """Tracked investigation hypothesis (supports multi-root-cause sets)."""

    id: str  # "H1", "H2", ...
    statement: str
    failure_class: str = "unknown"
    status: Literal["OPEN", "CONFIRMED", "REJECTED", "INCONCLUSIVE"] = "OPEN"
    evidence_ids: list[str] = Field(default_factory=list)
    disproving_metric: Optional[str] = None  # Powers "Why NOT B?" receipt
    disproving_evidence_id: Optional[str] = None
    score: float = 0.0


class FalsificationReceipt(BaseModel):
    """Audit-ready 'Why NOT B?' card showing runner-up hypothesis & verified disproving metric."""

    runner_up_hypothesis: str
    disproving_evidence_id: str
    disproving_metric: str
    evidence_bundle_sha256: str


class ClaimWithEvidence(BaseModel):
    """Atomic diagnostic claim bound to retrieved EV-* IDs (with optional AST-checked math)."""

    claim: str
    evidence_ids: list[str]
    formula: Optional[str] = None
    raw_value: Optional[float] = None
    derived_value: Optional[float] = None


class TraceEvent(BaseModel):
    """Single step in crash-safe streaming reasoning_trace.jsonl (7 FAQ Q47 items)."""

    step_index: int
    utc_ts: str
    phase: Literal[
        "INTAKE",
        "COALESCE",
        "TRIAGE",
        "DETECT",
        "ROUTE",
        "INVESTIGATE",
        "LOOP_BACK",
        "DIAGNOSE",
        "VERIFY",
        "SECURITY",
        "BUDGET",
        "HITL_RESUME",
    ]
    action: str
    tool_name: Optional[str] = None
    tool_args: Optional[dict[str, Any]] = None
    evidence_ids: list[str] = Field(default_factory=list)
    payload_sha256: Optional[str] = None
    hypotheses_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    rationale: str = ""
    flags: list[str] = Field(default_factory=list)  # e.g., INJECTION_SUSPECTED, SECURITY_VIOLATION


class UsageDeclaration(BaseModel):
    """Reproducibility & efficiency telemetry (all 6 FAQ Q78 metrics + PS Rule 9 & 10)."""

    incident_id: str
    model_provider: str
    model_id: str
    model_version: str
    temperature: float = 0.0
    seed: int = 42
    prompt_hash: str
    verifier_prompt_hash: str
    tool_schema_hash: str
    total_wall_clock_sec: float
    model_invocations: int
    tool_calls: int
    input_tokens: int
    cached_tokens: int = 0
    output_tokens: int
    total_tokens: int
    compute_utilization: dict[str, Any] = Field(default_factory=dict)
    external_services_used: list[str] = Field(default_factory=list)
    budget_tripped: bool = False
    budget_trip_reason: Optional[str] = None


class Level1Result(BaseModel):
    """Exact output of Track A -> Exact input to Track B (all 12 FAQ Q59 fields)."""

    incident_id: str
    summary: str
    initial_abnormal_signal: dict[str, Any]
    is_real_incident: bool
    false_alarm_evidence_refs: list[str] = Field(default_factory=list)
    failure_class: str
    playbooks_used: list[str] = Field(default_factory=list)
    severity: Literal["SEV1", "SEV2", "SEV3", "SEV4", "NONE"]
    severity_justification: str
    affected_components: list[str] = Field(default_factory=list)
    upstream_dependencies: list[str] = Field(default_factory=list)
    downstream_dependencies: list[str] = Field(default_factory=list)
    incident_timeline: list[dict[str, Any]] = Field(default_factory=list)
    evaluated_hypotheses: list[Hypothesis] = Field(default_factory=list)
    falsification_receipt: Optional[FalsificationReceipt] = None
    rca_status: Literal["DIAGNOSED", "FALSE_ALARM", "INCONCLUSIVE"]
    root_causes: list[str] = Field(default_factory=list)  # Supports single or multi-root-cause sets
    what_went_wrong: str
    where_it_occurred: str
    why_it_happened: str
    causal_chain: list[str] = Field(default_factory=list)
    confirmed_findings: list[ClaimWithEvidence] = Field(default_factory=list)
    assumptions_and_hypotheses: list[str] = Field(default_factory=list)
    missing_evidence_and_limitations: list[str] = Field(default_factory=list)
    confidence_level: Literal["HIGH", "MEDIUM", "LOW", "INCONCLUSIVE"]
    confidence_score: float = 0.0
    verifier_stage1: Literal["PASS", "PARTIAL", "FAIL"]
    verifier_stage2_entailment: Literal["PASS", "PARTIAL", "FAIL"]
    verifier_stage2_contradictions: str = "NONE"
    unverified_claims_stripped: int = 0
    evidence_references: list[EvidenceRef] = Field(default_factory=list)
    loop_backs_executed: int = 0
    injection_flags_detected: int = 0
    security_violations_blocked: int = 0
    trace_file: str
    usage_file: str
    state_file: str = ""


class RemediationProposal(BaseModel):
    """Track B Level 02 output model (all 8 FAQ Q60 fields; strictly NOT_APPLIED)."""

    applied: Literal[False] = False
    status: Literal["NOT_APPLIED"] = "NOT_APPLIED"
    action_type: Literal[
        "CODE_PATCH",
        "CONFIG_CHANGE",
        "INFRA_CHANGE",
        "PERMISSION_CHANGE",
        "DATA_CORRECTION",
        "WAIT",
        "ESCALATE",
        "NO_OP",
        "GATHER_EVIDENCE",
    ]
    target_component: str
    proposed_change: str
    justification: str
    risks: list[str] = Field(default_factory=list)
    impacted_components: list[str] = Field(default_factory=list)
    validation_approach: str
    validator_results: dict[str, Any] = Field(default_factory=dict)
    rollback_plan: str
    safety_linter: Literal["PASS", "FAIL", "SKIPPED"] = "PASS"


class HumanApprovalGate(BaseModel):
    """Hard HITL boundary — zero auto-execution even after APPROVE."""

    status: Literal["PENDING", "APPROVED", "REJECTED", "MORE_INVESTIGATION_REQUESTED"] = "PENDING"
    allowed_actions: list[str] = Field(
        default_factory=lambda: ["APPROVE", "REJECT", "REQUEST_MORE_INVESTIGATION"]
    )
    auto_execute_on_approve: Literal[False] = False
    operator_note: Optional[str] = None
    audit_receipt_sha256: Optional[str] = None


class ApprovalPackage(BaseModel):
    """Unified Level 01 + Level 02 machine-readable JSON package."""

    level1: Level1Result
    remediation_recommendation: Optional[RemediationProposal] = None
    human_approval_gate: HumanApprovalGate = Field(default_factory=HumanApprovalGate)


@runtime_checkable
class ReadOnlyBrokerProtocol(Protocol):
    """Strictly read-only tool interface exposed by Track A and consumable by Track B."""

    def query_logs(self, service: str, start_utc: str = "", end_utc: str = "", limit: int = 50) -> dict[str, Any]: ...
    def query_metrics(self, component: str, start_utc: str = "", end_utc: str = "") -> dict[str, Any]: ...
    def get_pipeline_runs(self, pipeline: Optional[str] = None, limit: int = 20) -> dict[str, Any]: ...
    def get_dependency_graph(self, component: Optional[str] = None) -> dict[str, Any]: ...
    def read_config(self, path: str) -> dict[str, Any]: ...
    def git_log_diff(self, ref: str = "HEAD~5..HEAD", path: Optional[str] = None) -> dict[str, Any]: ...
    def inspect_schema_dq(self, table: str) -> dict[str, Any]: ...
    def check_cloud_status(self, service: Optional[str] = None) -> dict[str, Any]: ...
    def search_past_incidents(self, query: str, limit: int = 5) -> dict[str, Any]: ...
