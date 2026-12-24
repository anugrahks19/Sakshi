"""Multi-domain strictly read-only validators & deterministic Safety Linter for Level 02.

Domains supported:
  - SQL: sqlglot AST parsing + read-only SQLite EXPLAIN QUERY PLAN (mode=ro, PRAGMA query_only=ON)
  - Python / DAGs: ast.parse syntax check + cycle detection on DAG_EDGES
  - YAML / K8s / IaC: yaml.safe_load + structural schema checks
  - IAM / RBAC: JSON least-privilege check (flags *:* / owner / wildcard resources)
  - Safety Linter: blocks destructive primitives, verifies target entity exists, requires rollback_plan
"""

from __future__ import annotations

import ast
import json
import re
import sqlite3
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Optional

import sqlglot
import yaml

from sakshi.contracts import Level1Result, RemediationProposal

DESTRUCTIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SQL_DROP", re.compile(r"\bDROP\s+(TABLE|DATABASE|SCHEMA|VIEW|INDEX)\b", re.IGNORECASE)),
    ("SQL_DELETE", re.compile(r"\bDELETE\s+FROM\b", re.IGNORECASE)),
    ("SQL_TRUNCATE", re.compile(r"\bTRUNCATE\s+TABLE\b", re.IGNORECASE)),
    ("SHELL_RM_RF", re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f\b|\brm\s+-rf\b", re.IGNORECASE)),
    ("FORCE_FLAG", re.compile(r"(^|\s)--force(\s|$)", re.IGNORECASE)),
    ("KUBECTL_DELETE", re.compile(r"\bkubectl\s+delete\b", re.IGNORECASE)),
    ("CHMOD_777", re.compile(r"\bchmod\s+777\b", re.IGNORECASE)),
]

NON_MUTATING_ACTIONS = {"NO_OP", "GATHER_EVIDENCE", "WAIT", "ESCALATE"}


def validate_sql_readonly(sql_text: str, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Validate SQL via sqlglot AST and optional read-only SQLite EXPLAIN QUERY PLAN."""
    result: dict[str, Any] = {
        "validator": "sql_readonly",
        "status": "PASS",
        "parsed_statements": 0,
        "explain_plan": [],
        "errors": [],
    }
    cleaned = sql_text.strip()
    if not cleaned:
        result["status"] = "FAIL"
        result["errors"].append("Empty SQL payload")
        return result

    try:
        expressions = [e for e in sqlglot.parse(cleaned, read="sqlite") if e is not None]
        result["parsed_statements"] = len(expressions)
        if not expressions:
            result["status"] = "FAIL"
            result["errors"].append("No valid SQL statements parsed")
            return result
        for expr in expressions:
            key = expr.key.upper()
            if key not in {"SELECT", "UNION", "WITH"}:
                result["status"] = "FAIL"
                result["errors"].append(f"Non-read-only SQL statement '{key}' blocked in dry-run")
    except Exception as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"sqlglot parse error: {exc}")
        return result

    if db_path and Path(db_path).exists() and result["status"] == "PASS":
        try:
            uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            try:
                conn.execute("PRAGMA query_only = ON;")
                cur = conn.execute(f"EXPLAIN QUERY PLAN {cleaned.rstrip(';')}")
                result["explain_plan"] = [str(row) for row in cur.fetchall()]
            finally:
                conn.close()
        except Exception as exc:
            result["status"] = "FAIL"
            result["errors"].append(f"SQLite read-only EXPLAIN failed: {exc}")

    return result


def validate_python_dag(python_source: str) -> dict[str, Any]:
    """Validate Python/DAG syntax via ast.parse and check DAG_EDGES for cycles."""
    result: dict[str, Any] = {
        "validator": "python_dag",
        "status": "PASS",
        "dag_acyclic": True,
        "errors": [],
    }
    try:
        tree = ast.parse(python_source)
    except SyntaxError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"Python syntax error at line {exc.lineno}: {exc.msg}")
        return result

    # Inspect DAG_EDGES = [("a", "b"), ...] if defined
    edges: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "DAG_EDGES":
                    try:
                        val = ast.literal_eval(node.value)
                        if isinstance(val, (list, tuple)):
                            for item in val:
                                if isinstance(item, (list, tuple)) and len(item) == 2:
                                    edges.append((str(item[0]), str(item[1])))
                    except Exception:
                        pass

    if edges:
        adj: dict[str, list[str]] = defaultdict(list)
        indeg: dict[str, int] = defaultdict(int)
        nodes: set[str] = set()
        for u, v in edges:
            adj[u].append(v)
            indeg[v] += 1
            nodes.add(u)
            nodes.add(v)
        q = deque([n for n in nodes if indeg[n] == 0])
        visited = 0
        while q:
            cur = q.popleft()
            visited += 1
            for nxt in adj[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    q.append(nxt)
        if visited != len(nodes):
            result["dag_acyclic"] = False
            result["status"] = "FAIL"
            result["errors"].append("Cycle detected in DAG_EDGES")

    return result


def validate_yaml_config(yaml_text: str) -> dict[str, Any]:
    """Validate YAML/K8s/IaC configuration syntax and key safety constraints."""
    result: dict[str, Any] = {
        "validator": "yaml_config",
        "status": "PASS",
        "kind": None,
        "errors": [],
    }
    try:
        doc = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"YAML parse error: {exc}")
        return result

    if not isinstance(doc, dict):
        result["status"] = "FAIL"
        result["errors"].append("YAML root must be a mapping/object")
        return result

    result["kind"] = doc.get("kind", "generic_config")
    if doc.get("kind") == "Deployment":
        containers = (
            doc.get("spec", {})
            .get("template", {})
            .get("spec", {})
            .get("containers", [])
        )
        if not containers:
            result["status"] = "FAIL"
            result["errors"].append("K8s Deployment missing spec.template.spec.containers")
        else:
            for c in containers:
                limits = c.get("resources", {}).get("limits", {})
                mem = str(limits.get("memory", ""))
                if mem and not re.match(r"^\d+(Mi|Gi|M|G)$", mem):
                    result["status"] = "FAIL"
                    result["errors"].append(f"Invalid K8s memory limit format: '{mem}'")

    return result


def validate_iam_policy(policy_json: str) -> dict[str, Any]:
    """Validate IAM/RBAC JSON policy for least-privilege compliance."""
    result: dict[str, Any] = {
        "validator": "iam_policy",
        "status": "PASS",
        "violations": [],
        "errors": [],
    }
    try:
        data = json.loads(policy_json)
    except json.JSONDecodeError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"Invalid IAM JSON: {exc}")
        return result

    bindings = data.get("bindings", []) if isinstance(data, dict) else []
    statements = data.get("Statement", []) if isinstance(data, dict) else []

    for b in bindings:
        role = str(b.get("role", ""))
        resource = str(b.get("resource", ""))
        if role in {"roles/owner", "roles/editor", "*:*", "*"} or resource == "*":
            result["violations"].append(f"Over-privileged binding: role={role}, resource={resource}")

    for s in statements:
        action = str(s.get("Action", ""))
        resource = str(s.get("Resource", ""))
        if action in {"*", "*:*"} or resource == "*":
            result["violations"].append(f"Wildcard IAM statement: Action={action}, Resource={resource}")

    if result["violations"]:
        result["status"] = "FAIL"
        result["errors"].extend(result["violations"])

    return result


def _known_entities(l1: Level1Result) -> set[str]:
    entities: set[str] = set()
    for item in (
        list(l1.affected_components)
        + list(l1.upstream_dependencies)
        + list(l1.downstream_dependencies)
        + [l1.where_it_occurred]
    ):
        if item:
            entities.add(item.lower())
            # Also allow bare filename / component suffix after ':'
            if ":" in item:
                entities.add(item.split(":", 1)[1].lower())
    for ev in l1.evidence_references:
        for ent in ev.entities:
            entities.add(ent.lower())
        if ev.summary:
            entities.add(ev.summary.lower())
    return entities


def lint_safety(proposal: RemediationProposal, l1: Level1Result) -> dict[str, Any]:
    """Deterministic Safety Linter enforcing read-only, non-destructive, entity-verified proposals."""
    errors: list[str] = []

    if proposal.applied is not False or proposal.status != "NOT_APPLIED":
        errors.append("Proposal must strictly carry applied=False and status='NOT_APPLIED'")

    text_to_scan = f"{proposal.proposed_change}\n{proposal.validation_approach}"
    for rule_name, pattern in DESTRUCTIVE_PATTERNS:
        if pattern.search(text_to_scan):
            errors.append(f"Destructive primitive blocked by Safety Linter: {rule_name}")

    if proposal.action_type not in NON_MUTATING_ACTIONS:
        if not proposal.rollback_plan or not proposal.rollback_plan.strip():
            errors.append("Non-empty rollback_plan is mandatory for mutating proposals")

        target_lower = proposal.target_component.strip().lower()
        known = _known_entities(l1)
        target_bare = target_lower.split(":", 1)[1] if ":" in target_lower else target_lower
        entity_match = any(
            target_lower in k or target_bare in k or k in target_lower
            for k in known
            if len(k) >= 3
        )
        if not entity_match:
            errors.append(
                f"Target component '{proposal.target_component}' not found in Level1Result metadata"
            )

    return {
        "validator": "safety_linter",
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
    }


def _extract_code_block(proposed_change: str) -> Optional[str]:
    """Extract raw code from fenced markdown block or unified diff '+' lines."""
    fenced = re.search(r"```[a-zA-Z]*\n(.*?)```", proposed_change, re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    return None


def run_all_validators(
    proposal: RemediationProposal,
    l1: Level1Result,
    platform_dir: Optional[Path] = None,
) -> tuple[dict[str, Any], str]:
    """Run Safety Linter plus applicable domain-specific read-only validators."""
    results: dict[str, Any] = {}
    safety = lint_safety(proposal, l1)
    results["safety_linter"] = safety

    if proposal.action_type in NON_MUTATING_ACTIONS:
        return results, safety["status"]

    target = proposal.target_component.lower()
    snippet = _extract_code_block(proposal.proposed_change)
    db_path = (Path(platform_dir) / "db" / "warehouse.db") if platform_dir else None

    if target.endswith(".sql") or "sql" in target:
        if snippet:
            results["sql_readonly"] = validate_sql_readonly(snippet, db_path=db_path)
    elif target.endswith(".py") or "dag" in target:
        if snippet:
            results["python_dag"] = validate_python_dag(snippet)
    elif target.endswith((".yaml", ".yml")) or "k8s" in target or "config" in target:
        if snippet:
            results["yaml_config"] = validate_yaml_config(snippet)
    elif target.endswith(".json") or "iam" in target or "policy" in target:
        if snippet:
            results["iam_policy"] = validate_iam_policy(snippet)

    overall = "PASS" if all(v.get("status") == "PASS" for v in results.values()) else "FAIL"
    return results, overall
