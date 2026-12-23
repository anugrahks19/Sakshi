"""Pinned reproducibility configuration, budget caps, and environment settings for Sakshi."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


@dataclass(frozen=True)
class BudgetConfig:
    """Hard multi-metric circuit-breaker limits (PS Rule 9 / FAQ Q78)."""

    max_wall_clock_sec: float = 480.0  # 8-min graceful checkpoint (well under 15-min limit)
    hard_wall_clock_sec: float = 600.0  # 10-min hard stop
    max_llm_calls: int = 12
    max_total_tokens: int = 60_000
    max_tool_calls: int = 35
    max_loop_backs: int = 3
    max_tool_payload_bytes: int = 8_192  # 8 KB cap per tool response
    # Incremental caps for stateful REQUEST_MORE_INVESTIGATION resumed turns
    resume_extra_llm_calls: int = 4
    resume_extra_tool_calls: int = 12
    resume_extra_wall_clock_sec: float = 180.0


@dataclass(frozen=True)
class LLMConfig:
    """Model-agnostic LLM configuration (Gemini / OpenAI / Ollama / Offline deterministic)."""

    provider: str = field(default_factory=lambda: os.getenv("SAKSHI_LLM_PROVIDER", "offline"))
    model_id: str = field(default_factory=lambda: os.getenv("SAKSHI_LLM_MODEL", "deterministic-local-v2.1"))
    model_version: str = field(default_factory=lambda: os.getenv("SAKSHI_LLM_VERSION", "2.1.0"))
    fast_model_id: str = field(default_factory=lambda: os.getenv("SAKSHI_FAST_MODEL", "deterministic-local-v2.1"))
    api_key_env: str = field(default_factory=lambda: os.getenv("SAKSHI_API_KEY_ENV", "GEMINI_API_KEY"))
    base_url: str = field(default_factory=lambda: os.getenv("SAKSHI_LLM_BASE_URL", ""))
    temperature: float = 0.0
    seed: int = int(os.getenv("SAKSHI_SEED", "42"))
    timeout_sec: float = 30.0


@dataclass(frozen=True)
class SakshiConfig:
    """Root runtime configuration with deterministic hashes for reproducibility (PS Rule 10)."""

    budget: BudgetConfig = field(default_factory=BudgetConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    playbooks_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "playbooks"
    )
    observation_mask_turn_age: int = 2
    playbook_confidence_threshold: float = 0.70

    @property
    def tool_schema_hash(self) -> str:
        tools = [
            "query_logs",
            "query_metrics",
            "get_pipeline_runs",
            "get_dependency_graph",
            "read_config",
            "git_log_diff",
            "inspect_schema_dq",
            "check_cloud_status",
            "search_past_incidents",
        ]
        return sha256_text(json.dumps(tools, sort_keys=True))[:16]
