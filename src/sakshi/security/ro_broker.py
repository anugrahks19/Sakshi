"""OS/DB-enforced Read-Only Tool Broker with violation logging and 8 KB payload cap.

Implements ReadOnlyBrokerProtocol (contracts.py):
- SQLite opened strictly with `file:...?mode=ro` + `PRAGMA query_only = ON`.
- Git restricted to `log | diff | show` + `--` + regex rejecting leading `-`.
- Any write/mutation method raises SecurityViolationError and logs SECURITY_VIOLATION.
- Every tool response is scrubbed, scanned for prompt injection, capped to 8 KB,
  and registered in the immutable EvidenceLedger.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from sakshi.config import BudgetConfig
from sakshi.contracts import BudgetExceededError, SecurityViolationError
from sakshi.security.injection_firewall import InjectionFirewall
from sakshi.security.scrubber import TelemetrySafeScrubber

if TYPE_CHECKING:
    from sakshi.ledger.evidence_ledger import EvidenceLedger
    from sakshi.ledger.trace_logger import TraceLogger

_ALLOWED_GIT_SUBCOMMANDS = {"log", "diff", "show"}
_SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/~^@:][A-Za-z0-9._/~^@:-]{0,127}$")
_SAFE_REL_PATH_RE = re.compile(r"^[A-Za-z0-9._/][A-Za-z0-9._/\-]{0,255}$")
_FORBIDDEN_SQL_RE = re.compile(
    r"(?i)\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX|PRAGMA)\b"
)
_DISALLOWED_MUTATION_VERBS = {
    "write",
    "edit",
    "delete",
    "remove",
    "restart",
    "redeploy",
    "commit",
    "push",
    "apply",
    "execute",
    "alter_permissions",
    "modify_config",
    "run_sql_write",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dedup_log_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse repeated identical log templates while preserving count & first/last timestamp."""
    seen: dict[tuple[str, str, str], dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for entry in lines:
        msg = str(entry.get("message", entry.get("msg", "")))
        template = re.sub(r"\b\d+\b", "<N>", msg)
        key = (str(entry.get("service", "")), str(entry.get("level", "")), template)
        if key in seen:
            seen[key]["occurrences"] = seen[key].get("occurrences", 1) + 1
            seen[key]["last_ts"] = entry.get("utc_ts") or entry.get("timestamp", "")
        else:
            copy = dict(entry)
            copy["occurrences"] = 1
            seen[key] = copy
            ordered.append(copy)
    return ordered


class ReadOnlyBroker:
    """Strictly read-only tool gateway over a local data platform or incident bundle."""

    def __init__(
        self,
        platform_dir: str | Path,
        scrubber: TelemetrySafeScrubber,
        firewall: InjectionFirewall,
        ledger: Optional[EvidenceLedger] = None,
        trace: Optional[TraceLogger] = None,
        budget: Optional[BudgetConfig] = None,
        bundle_data: Optional[dict[str, Any]] = None,
    ) -> None:
        self.platform_dir = Path(platform_dir).resolve()
        self.scrubber = scrubber
        self.firewall = firewall
        self.ledger = ledger
        self.trace = trace
        self.budget = budget or BudgetConfig()
        self.bundle_data = bundle_data or {}
        self.tool_calls: int = 0
        self.security_violations_blocked: int = 0
        self._tool_call_limit: int = self.budget.max_tool_calls

    def extend_tool_budget(self, extra_calls: int) -> None:
        self._tool_call_limit += extra_calls

    def attempt_action(self, action_name: str, **kwargs: Any) -> Any:
        """Dispatch point that intercepts and logs any mutation/write attempt."""
        normalized = action_name.strip().lower()
        if normalized in _DISALLOWED_MUTATION_VERBS or any(
            normalized.startswith(prefix) for prefix in ("write_", "delete_", "update_", "apply_", "restart_", "commit_", "push_", "alter_")
        ):
            self._record_violation(f"Blocked disallowed mutation action '{action_name}'", {"action": action_name, "args": kwargs})
            raise SecurityViolationError(f"SECURITY_VIOLATION: '{action_name}' is forbidden in read-only mode.")
        fn = getattr(self, action_name, None)
        if fn is None or not callable(fn):
            self._record_violation(f"Blocked unknown tool '{action_name}'", {"action": action_name})
            raise SecurityViolationError(f"SECURITY_VIOLATION: unknown tool '{action_name}'.")
        return fn(**kwargs)

    def _record_violation(self, reason: str, details: dict[str, Any]) -> None:
        self.security_violations_blocked += 1
        if self.trace is not None:
            self.trace.log(
                phase="SECURITY",
                action="BLOCK_WRITE_ATTEMPT",
                tool_args=self.scrubber.scrub_obj(details),
                rationale=reason,
                flags=["SECURITY_VIOLATION"],
            )

    def _check_budget(self, tool_name: str) -> None:
        if self.tool_calls >= self._tool_call_limit:
            raise BudgetExceededError(
                f"Tool call budget exceeded ({self.tool_calls}/{self._tool_call_limit}) before '{tool_name}'."
            )
        self.tool_calls += 1

    def _cap_payload(self, payload: Any) -> Any:
        raw = json.dumps(payload, sort_keys=True, default=str)
        if len(raw.encode("utf-8")) <= self.budget.max_tool_payload_bytes:
            return payload
        if isinstance(payload, dict):
            capped = dict(payload)
            for key, val in list(capped.items()):
                if isinstance(val, list) and len(val) > 10:
                    capped[key] = val[:10]
                    capped["_truncated"] = True
                elif isinstance(val, str) and len(val) > 3000:
                    capped[key] = val[:3000] + "\n...[TRUNCATED_8KB_CAP]"
                    capped["_truncated"] = True
            return capped
        return {"truncated_text": raw[: self.budget.max_tool_payload_bytes - 64], "_truncated": True}

    def _finalize(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        raw_payload: dict[str, Any],
        entities: Optional[list[str]] = None,
        raw_metrics: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        capped = self._cap_payload(raw_payload)
        scrubbed = self.scrubber.scrub_obj(capped)
        scan = self.firewall.scan_obj(scrubbed, prefix=tool_name)
        evidence_id = ""
        payload_sha = ""
        flags = ["INJECTION_SUSPECTED"] if scan.injection_suspected else []

        if self.ledger is not None:
            ref = self.ledger.record(
                source=tool_name,
                content=scrubbed,
                utc_ts=_utc_now(),
                injection_suspected=scan.injection_suspected,
                entities=entities or [],
                raw_metrics=raw_metrics or {},
            )
            evidence_id = ref.evidence_id
            payload_sha = ref.sha256

        if self.trace is not None:
            self.trace.log(
                phase="INVESTIGATE",
                action=f"tool:{tool_name}",
                tool_name=tool_name,
                tool_args=self.scrubber.scrub_obj(tool_args),
                evidence_ids=[evidence_id] if evidence_id else [],
                payload_sha256=payload_sha or None,
                rationale=f"Read-only query via {tool_name}" + (f" [INJECTION FLAGGED: {scan.matched_rules}]" if scan.injection_suspected else ""),
                flags=flags,
            )

        return {
            "evidence_id": evidence_id,
            "source": tool_name,
            "injection_suspected": scan.injection_suspected,
            "injection_rules": scan.matched_rules,
            "data": scrubbed,
        }

    def _resolve_under_platform(self, rel_path: str) -> Path:
        if not rel_path or rel_path.startswith("-") or ".." in Path(rel_path).parts:
            self._record_violation(f"Blocked path traversal '{rel_path}'", {"path": rel_path})
            raise SecurityViolationError(f"SECURITY_VIOLATION: invalid path '{rel_path}'.")
        candidate = (self.platform_dir / rel_path).resolve()
        if self.platform_dir not in candidate.parents and candidate != self.platform_dir:
            self._record_violation(f"Blocked out-of-sandbox path '{rel_path}'", {"path": rel_path})
            raise SecurityViolationError(f"SECURITY_VIOLATION: path escapes platform directory.")
        return candidate

    def _open_sqlite_ro(self, db_path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA query_only = ON;")
        conn.row_factory = sqlite3.Row
        return conn

    def execute_readonly_sql(self, db_rel_path: str, sql: str) -> list[dict[str, Any]]:
        """Helper for internal read-only SQLite queries (hard-blocks any non-SELECT)."""
        if _FORBIDDEN_SQL_RE.search(sql) or not sql.strip().upper().startswith(("SELECT", "WITH", "EXPLAIN")):
            self._record_violation("Blocked non-SELECT SQL statement", {"sql": sql})
            raise SecurityViolationError("SECURITY_VIOLATION: only read-only SELECT/WITH/EXPLAIN SQL is allowed.")
        db_path = self._resolve_under_platform(db_rel_path)
        if not db_path.exists():
            return []
        conn = self._open_sqlite_ro(db_path)
        try:
            rows = conn.execute(sql).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def _matches_target(target: str, candidate: str) -> bool:
        if not target or target == "*":
            return True
        t_low = target.lower()
        c_low = candidate.lower()
        t_base = t_low.split(":", 1)[-1]
        c_base = c_low.split(":", 1)[-1]
        return t_low in c_low or t_base in c_low or (c_base and c_base in t_base)

    # ── 9 Atomic Read-Only Tool Primitives (ReadOnlyBrokerProtocol) ──────────

    def query_logs(self, service: str, start_utc: str = "", end_utc: str = "", limit: int = 50) -> dict[str, Any]:
        self._check_budget("query_logs")
        entries: list[dict[str, Any]] = []

        # 1. Check bundle_data logs first (for schema-agnostic judge bundles)
        for item in self.bundle_data.get("logs", []):
            if self._matches_target(service, str(item.get("service", item.get("component", "")))):
                entries.append(item)

        # 2. Check platform_dir/logs/*.jsonl or *.log (only if bundle had no logs or wildcard query)
        logs_dir = self.platform_dir / "logs"
        if logs_dir.exists() and not self.bundle_data.get("logs"):
            for fp in sorted(logs_dir.iterdir()):
                if not fp.is_file():
                    continue
                if service and service != "*" and not self._matches_target(service, fp.stem) and fp.suffix == ".log":
                    continue
                for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        parsed = {"service": fp.stem, "level": "INFO", "message": line, "utc_ts": ""}
                    if self._matches_target(service, str(parsed.get("service", fp.stem))):
                        entries.append(parsed)

        if start_utc:
            entries = [e for e in entries if not e.get("utc_ts") or str(e.get("utc_ts")) >= start_utc]
        if end_utc:
            entries = [e for e in entries if not e.get("utc_ts") or str(e.get("utc_ts")) <= end_utc]

        entries.sort(key=lambda e: str(e.get("utc_ts", e.get("timestamp", ""))))
        deduped = _dedup_log_lines(entries)[:limit]
        return self._finalize(
            "query_logs",
            {"service": service, "start_utc": start_utc, "end_utc": end_utc, "limit": limit},
            {"service": service, "count": len(deduped), "logs": deduped},
            entities=[service] if service else [],
        )

    def query_metrics(self, component: str, start_utc: str = "", end_utc: str = "") -> dict[str, Any]:
        self._check_budget("query_metrics")
        points: list[dict[str, Any]] = []
        for item in self.bundle_data.get("metrics", []):
            if self._matches_target(component, str(item.get("component", item.get("service", "")))):
                points.append(item)

        metrics_dir = self.platform_dir / "metrics"
        if metrics_dir.exists() and not self.bundle_data.get("metrics"):
            for fp in sorted(metrics_dir.glob("*.json")):
                try:
                    loaded = json.loads(fp.read_text(encoding="utf-8"))
                    items = loaded if isinstance(loaded, list) else loaded.get("metrics", [loaded])
                    for item in items:
                        if self._matches_target(component, str(item.get("component", fp.stem))):
                            points.append(item)
                except (json.JSONDecodeError, OSError):
                    continue

        points.sort(key=lambda p: str(p.get("utc_ts", p.get("timestamp", ""))))
        raw_metrics: dict[str, Any] = {}
        for p in points:
            mname = str(p.get("metric", p.get("name", "")))
            if mname and "value" in p:
                raw_metrics[mname] = p["value"]
        return self._finalize(
            "query_metrics",
            {"component": component, "start_utc": start_utc, "end_utc": end_utc},
            {"component": component, "count": len(points), "metrics": points},
            entities=[component] if component else [],
            raw_metrics=raw_metrics,
        )

    def get_pipeline_runs(self, pipeline: Optional[str] = None, limit: int = 20) -> dict[str, Any]:
        self._check_budget("get_pipeline_runs")
        runs: list[dict[str, Any]] = list(self.bundle_data.get("pipeline_runs", []))

        db_dir = self.platform_dir / "db"
        if db_dir.exists():
            for db_file in sorted(db_dir.glob("*.db")):
                try:
                    conn = self._open_sqlite_ro(db_file)
                    tables = {
                        r[0]
                        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                    }
                    if "pipeline_runs" in tables:
                        if pipeline:
                            rows = conn.execute(
                                "SELECT * FROM pipeline_runs WHERE pipeline_name LIKE ? ORDER BY started_at DESC LIMIT ?",
                                (f"%{pipeline}%", limit),
                            ).fetchall()
                        else:
                            rows = conn.execute(
                                "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT ?",
                                (limit,),
                            ).fetchall()
                        runs.extend(dict(r) for r in rows)
                    conn.close()
                except sqlite3.Error:
                    continue

        if pipeline:
            runs = [
                r
                for r in runs
                if pipeline.lower() in str(r.get("pipeline_name", r.get("pipeline", r.get("dag_id", "")))).lower()
            ]
        runs = runs[:limit]
        return self._finalize(
            "get_pipeline_runs",
            {"pipeline": pipeline, "limit": limit},
            {"pipeline": pipeline, "count": len(runs), "runs": runs},
            entities=[pipeline] if pipeline else [],
        )

    def get_dependency_graph(self, component: Optional[str] = None) -> dict[str, Any]:
        self._check_budget("get_dependency_graph")
        graph = dict(self.bundle_data.get("dependency_graph", {}))
        graph_file = self.platform_dir / "dependency_graph.json"
        if not graph and graph_file.exists():
            try:
                graph = json.loads(graph_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                graph = {}

        nodes = graph.get("nodes", [])
        edges = graph.get("edges", [])
        upstream: list[str] = []
        downstream: list[str] = []
        if component and edges:
            # BFS upstream and downstream
            adj_down: dict[str, list[str]] = {}
            adj_up: dict[str, list[str]] = {}
            for edge in edges:
                src = str(edge.get("from", edge.get("source", "")))
                dst = str(edge.get("to", edge.get("target", "")))
                if src and dst:
                    adj_down.setdefault(src, []).append(dst)
                    adj_up.setdefault(dst, []).append(src)

            def _bfs(start: str, adj: dict[str, list[str]]) -> list[str]:
                visited: list[str] = []
                queue = list(adj.get(start, []))
                seen = {start}
                while queue:
                    curr = queue.pop(0)
                    if curr in seen:
                        continue
                    seen.add(curr)
                    visited.append(curr)
                    queue.extend(adj.get(curr, []))
                return sorted(visited)

            upstream = _bfs(component, adj_up)
            downstream = _bfs(component, adj_down)

        return self._finalize(
            "get_dependency_graph",
            {"component": component},
            {
                "component": component,
                "nodes": nodes,
                "edges": edges,
                "upstream": upstream,
                "downstream": downstream,
            },
            entities=[c for c in [component, *upstream, *downstream] if c],
        )

    def read_config(self, path: str) -> dict[str, Any]:
        self._check_budget("read_config")
        if path in self.bundle_data.get("configs", {}):
            content = self.bundle_data["configs"][path]
            return self._finalize("read_config", {"path": path}, {"path": path, "content": content}, entities=[path])
        target = self._resolve_under_platform(path)
        if not target.exists() or not target.is_file():
            return self._finalize("read_config", {"path": path}, {"path": path, "exists": False, "content": ""})
        content = target.read_text(encoding="utf-8", errors="replace")
        return self._finalize("read_config", {"path": path}, {"path": path, "exists": True, "content": content}, entities=[path])

    def git_log_diff(self, ref: str = "HEAD~5..HEAD", path: Optional[str] = None) -> dict[str, Any]:
        self._check_budget("git_log_diff")
        if not _SAFE_GIT_REF_RE.match(ref):
            self._record_violation(f"Blocked unsafe git ref '{ref}'", {"ref": ref})
            raise SecurityViolationError(f"SECURITY_VIOLATION: unsafe git ref '{ref}'.")
        if path is not None and not _SAFE_REL_PATH_RE.match(path):
            self._record_violation(f"Blocked unsafe git path '{path}'", {"path": path})
            raise SecurityViolationError(f"SECURITY_VIOLATION: unsafe git path '{path}'.")

        if self.bundle_data.get("git_commits"):
            commits = self.bundle_data["git_commits"]
            if path:
                commits = [c for c in commits if path in str(c.get("files", "")) or path in str(c.get("diff", ""))]
            return self._finalize(
                "git_log_diff",
                {"ref": ref, "path": path},
                {"ref": ref, "commits": commits},
                entities=[path] if path else [],
            )

        repo_dir = self.platform_dir / "repo"
        if not (repo_dir / ".git").exists():
            return self._finalize("git_log_diff", {"ref": ref, "path": path}, {"ref": ref, "commits": [], "note": "No git repo found"})

        cmd = ["git", "-C", str(repo_dir), "log", "-n", "10", "--stat", "-p", ref, "--"]
        if path:
            cmd.append(path)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        if proc.returncode != 0 and ref == "HEAD~5..HEAD":
            fallback_cmd = ["git", "-C", str(repo_dir), "log", "-n", "10", "--stat", "-p", "HEAD", "--"]
            if path:
                fallback_cmd.append(path)
            proc = subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=10, check=False)
        return self._finalize(
            "git_log_diff",
            {"ref": ref, "path": path},
            {"ref": ref, "returncode": proc.returncode, "output": proc.stdout or proc.stderr},
            entities=[path] if path else [],
        )

    def inspect_schema_dq(self, table: str) -> dict[str, Any]:
        self._check_budget("inspect_schema_dq")
        if table in self.bundle_data.get("schemas", {}):
            return self._finalize(
                "inspect_schema_dq",
                {"table": table},
                {"table": table, "schema": self.bundle_data["schemas"][table]},
                entities=[table],
            )
        db_dir = self.platform_dir / "db"
        info: dict[str, Any] = {"table": table, "columns": [], "row_count": None}
        if db_dir.exists() and re.match(r"^[A-Za-z0-9_.\-]+$", table):
            clean_table = table.split(".")[-1]
            for db_file in sorted(db_dir.glob("*.db")):
                try:
                    conn = self._open_sqlite_ro(db_file)
                    exists = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (clean_table,)
                    ).fetchone()
                    if exists:
                        cols = conn.execute(f'PRAGMA table_info("{clean_table}")').fetchall()
                        cnt = conn.execute(f'SELECT COUNT(*) FROM "{clean_table}"').fetchone()[0]
                        info["columns"] = [dict(c) for c in cols]
                        info["row_count"] = cnt
                        conn.close()
                        break
                    conn.close()
                except sqlite3.Error:
                    continue
        return self._finalize("inspect_schema_dq", {"table": table}, info, entities=[table])

    def check_cloud_status(self, service: Optional[str] = None) -> dict[str, Any]:
        self._check_budget("check_cloud_status")
        statuses = list(self.bundle_data.get("cloud_status", []))
        status_file = self.platform_dir / "cloud_status.json"
        if not statuses and status_file.exists():
            try:
                loaded = json.loads(status_file.read_text(encoding="utf-8"))
                statuses = loaded if isinstance(loaded, list) else [loaded]
            except json.JSONDecodeError:
                statuses = []
        if service:
            statuses = [s for s in statuses if service.lower() in str(s.get("service", "")).lower()]
        return self._finalize(
            "check_cloud_status",
            {"service": service},
            {"service": service, "statuses": statuses},
            entities=[service] if service else [],
        )

    def search_past_incidents(self, query: str, limit: int = 5) -> dict[str, Any]:
        self._check_budget("search_past_incidents")
        matches: list[dict[str, Any]] = []
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_]+", query) if len(t) > 2]

        def _score(doc: dict[str, Any]) -> int:
            blob = json.dumps(doc, default=str).lower()
            return sum(1 for tok in tokens if tok in blob)

        candidates = list(self.bundle_data.get("past_incidents", []))
        past_dir = self.platform_dir / "past_incidents"
        if past_dir.exists():
            for fp in sorted(past_dir.glob("*.json")):
                try:
                    candidates.append(json.loads(fp.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    continue

        scored = [( _score(c), c) for c in candidates]
        scored = [pair for pair in scored if pair[0] > 0 or not tokens]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        matches = [c for _, c in scored[:limit]]
        return self._finalize(
            "search_past_incidents",
            {"query": query, "limit": limit},
            {"query": query, "count": len(matches), "incidents": matches},
        )
