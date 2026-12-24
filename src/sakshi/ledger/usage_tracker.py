"""Reproducibility & efficiency telemetry tracker (all 6 FAQ Q78 metrics + hard budget breaker)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

try:
    import resource
except ImportError:  # Windows does not provide Unix `resource` module
    resource = None  # type: ignore[assignment]

from sakshi.config import BudgetConfig, LLMConfig, SakshiConfig
from sakshi.contracts import BudgetExceededError, UsageDeclaration


def _compute_utilization() -> dict[str, float | int]:
    if resource is not None:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return {
            "cpu_user_sec": round(usage.ru_utime, 4),
            "cpu_sys_sec": round(usage.ru_stime, 4),
            "max_rss_kb": int(usage.ru_maxrss),
        }
    t = os.times()
    return {
        "cpu_user_sec": round(t.user, 4),
        "cpu_sys_sec": round(t.system, 4),
        "max_rss_kb": 0,
    }


class UsageTracker:
    """Tracks wall time, LLM invocations, tool calls, tokens, compute, and external APIs."""

    def __init__(
        self,
        incident_id: str,
        config: SakshiConfig,
        prompt_hash: str,
        verifier_prompt_hash: str,
    ) -> None:
        self.incident_id = incident_id
        self.config = config
        self.budget: BudgetConfig = config.budget
        self.llm: LLMConfig = config.llm
        self.prompt_hash = prompt_hash
        self.verifier_prompt_hash = verifier_prompt_hash

        self._start_monotonic = time.monotonic()
        self._wall_limit = self.budget.max_wall_clock_sec
        self._llm_call_limit = self.budget.max_llm_calls
        self._token_limit = self.budget.max_total_tokens

        self.model_invocations: int = 0
        self.input_tokens: int = 0
        self.cached_tokens: int = 0
        self.output_tokens: int = 0
        self.external_services_used: set[str] = set()
        self.budget_tripped: bool = False
        self.budget_trip_reason: Optional[str] = None

    def extend_for_resume(self) -> None:
        """Apply incremental budget cap for stateful REQUEST_MORE_INVESTIGATION turns."""
        self._wall_limit += self.budget.resume_extra_wall_clock_sec
        self._llm_call_limit += self.budget.resume_extra_llm_calls
        self.budget_tripped = False
        self.budget_trip_reason = None

    @property
    def elapsed_sec(self) -> float:
        return round(time.monotonic() - self._start_monotonic, 3)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def check_budget(self) -> None:
        if self.elapsed_sec >= self._wall_limit:
            self.budget_tripped = True
            self.budget_trip_reason = f"Wall-clock cap reached ({self.elapsed_sec:.1f}s >= {self._wall_limit:.1f}s)"
            raise BudgetExceededError(self.budget_trip_reason)
        if self.model_invocations >= self._llm_call_limit:
            self.budget_tripped = True
            self.budget_trip_reason = f"LLM call cap reached ({self.model_invocations}/{self._llm_call_limit})"
            raise BudgetExceededError(self.budget_trip_reason)
        if self.total_tokens >= self._token_limit:
            self.budget_tripped = True
            self.budget_trip_reason = f"Token cap reached ({self.total_tokens}/{self._token_limit})"
            raise BudgetExceededError(self.budget_trip_reason)

    def record_llm_call(
        self,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
        external_service: Optional[str] = None,
    ) -> None:
        self.model_invocations += 1
        self.input_tokens += max(0, input_tokens)
        self.output_tokens += max(0, output_tokens)
        self.cached_tokens += max(0, cached_tokens)
        if external_service:
            self.external_services_used.add(external_service)

    def build_declaration(self, tool_calls: int) -> UsageDeclaration:
        return UsageDeclaration(
            incident_id=self.incident_id,
            model_provider=self.llm.provider,
            model_id=self.llm.model_id,
            model_version=self.llm.model_version,
            temperature=self.llm.temperature,
            seed=self.llm.seed,
            prompt_hash=self.prompt_hash,
            verifier_prompt_hash=self.verifier_prompt_hash,
            tool_schema_hash=self.config.tool_schema_hash,
            total_wall_clock_sec=self.elapsed_sec,
            model_invocations=self.model_invocations,
            tool_calls=tool_calls,
            input_tokens=self.input_tokens,
            cached_tokens=self.cached_tokens,
            output_tokens=self.output_tokens,
            total_tokens=self.total_tokens,
            compute_utilization=_compute_utilization(),
            external_services_used=sorted(self.external_services_used),
            budget_tripped=self.budget_tripped,
            budget_trip_reason=self.budget_trip_reason,
        )

    def export(self, output_path: str | Path, tool_calls: int) -> UsageDeclaration:
        decl = self.build_declaration(tool_calls=tool_calls)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(decl.model_dump(), indent=2), encoding="utf-8")
        return decl
