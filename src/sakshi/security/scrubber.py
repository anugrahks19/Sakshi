"""Telemetry-safe deterministic PII & secret scrubber with observability allowlist.

Masks secrets/PII on ingress and egress using deterministic regexes while preserving
UUIDv4 correlation IDs, Git commit SHAs, cloud regions, pod/service names, and SQL identifiers.
Maintains a strictly in-memory ephemeral correlation map (never persisted to disk).
"""

from __future__ import annotations

import re
from typing import Any

# Observability allowlist: values matching these must NEVER be redacted.
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_CLOUD_REGION_RE = re.compile(
    r"^(?:us|eu|ap|asia|sa|me|af|ca|northamerica|southamerica|australia)-[a-z]+-\d+[a-z]?$"
)
_POD_OR_SERVICE_RE = re.compile(r"^[a-z][a-z0-9_-]{1,62}(?:-[0-9a-f]{5,10}-[a-z0-9]{5})?$")

# Ordered secret/PII patterns (most specific first)
_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")),
    ("AWS_ACCESS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GCP_API_KEY", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("OPENAI_KEY", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("BEARER_TOKEN", re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9_\-\.=]{16,}")),
    ("CONN_STRING_SECRET", re.compile(r"(?i)((?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:\s]+:)([^@\s]+)(@)")),
    ("GENERIC_SECRET_KV", re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|auth[_-]?token|access[_-]?token)\s*[:=]\s*['\"]?([^\s'\",;}{]{8,})['\"]?")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+\d{1,3}[\s\-]?)?(?:\(\d{3}\)|\d{3})[\s\-]\d{3}[\s\-]\d{4}(?!\d)")),
]


class TelemetrySafeScrubber:
    """Symmetric ingress/egress PII & secret scrubber with ephemeral in-memory correlation."""

    def __init__(self) -> None:
        # Strictly in-memory map: raw_secret -> stable placeholder for this run only.
        self._correlation_map: dict[str, str] = {}
        self._counters: dict[str, int] = {}
        self.redaction_count: int = 0

    @staticmethod
    def is_allowlisted(value: str) -> bool:
        stripped = value.strip()
        if not stripped:
            return True
        if _UUID_RE.match(stripped) or _GIT_SHA_RE.match(stripped) or _CLOUD_REGION_RE.match(stripped):
            return True
        return False

    def _placeholder(self, kind: str, raw: str) -> str:
        if raw in self._correlation_map:
            return self._correlation_map[raw]
        idx = self._counters.get(kind, 0) + 1
        self._counters[kind] = idx
        token = f"<REDACTED_{kind}_{idx}>"
        self._correlation_map[raw] = token
        self.redaction_count += 1
        return token

    def scrub_text(self, text: str) -> str:
        if not text:
            return text
        result = text

        for kind, pattern in _SECRET_PATTERNS:
            if kind == "BEARER_TOKEN":
                def _repl_bearer(m: re.Match[str]) -> str:
                    secret = m.group(0)[len(m.group(1)):]
                    if self.is_allowlisted(secret):
                        return m.group(0)
                    return f"{m.group(1)}{self._placeholder(kind, secret)}"
                result = pattern.sub(_repl_bearer, result)
            elif kind == "CONN_STRING_SECRET":
                def _repl_conn(m: re.Match[str]) -> str:
                    return f"{m.group(1)}{self._placeholder(kind, m.group(2))}{m.group(3)}"
                result = pattern.sub(_repl_conn, result)
            elif kind == "GENERIC_SECRET_KV":
                def _repl_kv(m: re.Match[str]) -> str:
                    val = m.group(2)
                    if val.startswith("<REDACTED_") or self.is_allowlisted(val) or _POD_OR_SERVICE_RE.match(val):
                        return m.group(0)
                    return m.group(0).replace(val, self._placeholder(kind, val), 1)
                result = pattern.sub(_repl_kv, result)
            else:
                def _repl_simple(m: re.Match[str]) -> str:
                    raw = m.group(0)
                    if raw.startswith("<REDACTED_") or self.is_allowlisted(raw):
                        return raw
                    return self._placeholder(kind, raw)
                result = pattern.sub(_repl_simple, result)

        return result

    def scrub_obj(self, obj: Any) -> Any:
        """Recursively scrub strings inside dicts, lists, and tuples."""
        if isinstance(obj, str):
            return self.scrub_text(obj)
        if isinstance(obj, list):
            return [self.scrub_obj(item) for item in obj]
        if isinstance(obj, tuple):
            return tuple(self.scrub_obj(item) for item in obj)
        if isinstance(obj, dict):
            return {
                (self.scrub_text(k) if isinstance(k, str) else k): self.scrub_obj(v)
                for k, v in obj.items()
            }
        return obj
