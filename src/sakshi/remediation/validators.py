"""Multi-domain strictly read-only validators & deterministic Safety Linter for Level 02 (v2.2 Fail-Closed).

Domains supported:
  - SQL: sqlglot AST (walks full tree blocking mutations/PRAGMA/CTE-DML) + read-only SQLite EXPLAIN QUERY PLAN
         (fails closed when a supplied db_path is missing or inaccessible)
  - Python / DAGs: ast.parse syntax check + cycle detection on literal DAG_EDGES
                   (fails closed on dynamic/non-literal DAG_EDGES without executing Python)
  - YAML / K8s / IaC: yaml.safe_load + strict type-guarded schema checks (no AttributeError on null/malformed docs)
  - IAM / RBAC: strict JSON object validation, normalized scalar/list Action/Resource, blocks wildcards & broad roles
  - Safety Linter: blocks destructive primitives, rejects empty/whitespace targets, exact/canonical entity verification,
                   requires non-empty rollback_plan
  - Domain Snippet Enforcement: requires fenced code block for mutating SQL/Python/YAML/IAM proposals (fail closed)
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
from sqlglot import exp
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

FORBIDDEN_SQL_NODES = (
    exp.Delete,
    exp.Insert,
    exp.Update,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Pragma,
    exp.Merge,
    exp.Grant,
    exp.Revoke,
)

BROAD_GCP_ROLES = {"roles/owner", "roles/editor", "*", "*:*"}


def validate_sql_readonly(
    sql_text: str,
    db_path: Optional[Path] = None,
    require_schema: bool = False,
) -> dict[str, Any]:
    """Validate SQL via full-AST sqlglot check and optional read-only SQLite EXPLAIN QUERY PLAN."""
    result: dict[str, Any] = {
        "validator": "sql_readonly",
        "status": "PASS",
        "parsed_statements": 0,
        "schema_validated": False,
        "validation_mode": "syntax_only",
        "explain_plan": [],
        "errors": [],
    }
    cleaned = sql_text.strip()
    if not cleaned:
        result["status"] = "FAIL"
        result["errors"].append("Empty SQL payload")
        return result

    # Quick pre-check for SQLite PRAGMA/ATTACH which sqlglot may parse as Command/Pragma
    if re.search(r"\b(PRAGMA|ATTACH|DETACH|VACUUM|REINDEX)\b", cleaned, re.IGNORECASE):
        result["status"] = "FAIL"
        result["errors"].append("Blocked SQLite administrative/mutating statement (PRAGMA/ATTACH/VACUUM)")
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
            if key not in {"SELECT", "UNION"}:
                result["status"] = "FAIL"
                result["errors"].append(f"Non-read-only SQL statement '{key}' blocked in dry-run")
            # Walk entire AST to catch CTE-wrapped mutations like `WITH x AS (SELECT 1) DELETE FROM ...`
            for node in expr.walk():
                if isinstance(node, FORBIDDEN_SQL_NODES):
                    result["status"] = "FAIL"
                    result["errors"].append(f"Mutating/disallowed SQL AST node '{type(node).__name__}' blocked")
    except Exception as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"sqlglot parse error: {exc}")
        return result

    if result["status"] != "PASS":
        return result

    if db_path is not None:
        resolved = Path(db_path)
        if not resolved.exists() or not resolved.is_file():
            result["status"] = "FAIL"
            result["errors"].append(f"Supplied SQLite database does not exist or is inaccessible: {resolved}")
            return result
        try:
            uri = f"file:{resolved.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            try:
                conn.execute("PRAGMA query_only = ON;")
                cur = conn.execute(f"EXPLAIN QUERY PLAN {cleaned.rstrip(';')}")
                result["explain_plan"] = [str(row) for row in cur.fetchall()]
                result["schema_validated"] = True
                result["validation_mode"] = "schema_verified"
            finally:
                conn.close()
        except Exception as exc:
            result["status"] = "FAIL"
            result["errors"].append(f"SQLite read-only EXPLAIN failed: {exc}")
    elif require_schema:
        result["status"] = "FAIL"
        result["errors"].append("Schema validation required but no database path was supplied")

    return result


def validate_python_dag(python_source: str) -> dict[str, Any]:
    """Validate Python/DAG syntax via ast.parse and check literal DAG_EDGES for cycles.

    Fails closed on dynamic/non-literal DAG_EDGES definitions (never executes submitted Python).
    """
    result: dict[str, Any] = {
        "validator": "python_dag",
        "status": "PASS",
        "dag_acyclic": True,
        "dag_edges_verified": False,
        "errors": [],
    }
    if not python_source or not python_source.strip():
        result["status"] = "FAIL"
        result["errors"].append("Empty Python source")
        return result

    try:
        tree = ast.parse(python_source)
    except SyntaxError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"Python syntax error at line {exc.lineno}: {exc.msg}")
        return result

    edges: list[tuple[str, str]] = []
    saw_dag_edges = False

    for node in ast.walk(tree):
        value_node = None
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "DAG_EDGES":
                    saw_dag_edges = True
                    value_node = node.value
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "DAG_EDGES":
                saw_dag_edges = True
                value_node = node.value

        if value_node is not None:
            try:
                val = ast.literal_eval(value_node)
            except Exception:
                result["status"] = "FAIL"
                result["dag_acyclic"] = False
                result["errors"].append(
                    "Dynamic or non-literal DAG_EDGES assignment cannot be statically verified without execution"
                )
                return result
            if not isinstance(val, (list, tuple)):
                result["status"] = "FAIL"
                result["errors"].append("DAG_EDGES must be a literal list or tuple of 2-tuples")
                return result
            for item in val:
                if not isinstance(item, (list, tuple)) or len(item) != 2:
                    result["status"] = "FAIL"
                    result["errors"].append(f"Malformed DAG edge entry: {item!r}")
                    return result
                edges.append((str(item[0]), str(item[1])))

    if saw_dag_edges:
        result["dag_edges_verified"] = True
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
    """Validate YAML/K8s/IaC configuration syntax and strict structural types (zero unhandled exceptions)."""
    result: dict[str, Any] = {
        "validator": "yaml_config",
        "status": "PASS",
        "kind": None,
        "errors": [],
    }
    if not yaml_text or not yaml_text.strip():
        result["status"] = "FAIL"
        result["errors"].append("Empty YAML payload")
        return result

    try:
        doc = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"YAML parse error: {exc}")
        return result

    if not isinstance(doc, dict) or not doc:
        result["status"] = "FAIL"
        result["errors"].append("YAML root must be a non-empty mapping/object")
        return result

    result["kind"] = doc.get("kind", "generic_config")
    if doc.get("kind") == "Deployment":
        spec = doc.get("spec")
        if not isinstance(spec, dict):
            result["status"] = "FAIL"
            result["errors"].append("K8s Deployment field 'spec' must be a mapping")
            return result
        template = spec.get("template")
        if not isinstance(template, dict):
            result["status"] = "FAIL"
            result["errors"].append("K8s Deployment field 'spec.template' must be a mapping")
            return result
        pod_spec = template.get("spec")
        if not isinstance(pod_spec, dict):
            result["status"] = "FAIL"
            result["errors"].append("K8s Deployment field 'spec.template.spec' must be a mapping")
            return result
        containers = pod_spec.get("containers")
        if not isinstance(containers, list) or not containers:
            result["status"] = "FAIL"
            result["errors"].append("K8s Deployment field 'spec.template.spec.containers' must be a non-empty list")
            return result

        for idx, c in enumerate(containers):
            if not isinstance(c, dict):
                result["status"] = "FAIL"
                result["errors"].append(f"K8s container at index {idx} must be a mapping, got {type(c).__name__}")
                continue
            resources = c.get("resources")
            if resources is not None and not isinstance(resources, dict):
                result["status"] = "FAIL"
                result["errors"].append(f"Container[{idx}].resources must be a mapping")
                continue
            limits = (resources or {}).get("limits")
            if limits is not None and not isinstance(limits, dict):
                result["status"] = "FAIL"
                result["errors"].append(f"Container[{idx}].resources.limits must be a mapping")
                continue
            mem = (limits or {}).get("memory")
            if mem is not None and not re.match(r"^\d+(Mi|Gi|M|G)$", str(mem)):
                result["status"] = "FAIL"
                result["errors"].append(f"Invalid K8s memory limit format at container[{idx}]: '{mem}'")

    return result


def _normalize_str_list(val: Any, field_name: str, errors: list[str]) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [val]
    if isinstance(val, list):
        out: list[str] = []
        for item in val:
            if not isinstance(item, str) or not item.strip():
                errors.append(f"IAM field '{field_name}' contains non-string or empty entry: {item!r}")
            else:
                out.append(item.strip())
        return out
    errors.append(f"IAM field '{field_name}' must be a string or list of strings, got {type(val).__name__}")
    return []


def _is_unsafe_iam_action(action: str) -> bool:
    a = action.strip()
    if a in {"*", "*:*"}:
        return True
    # Conservative least-privilege: reject service-wide wildcards like s3:*, iam:*, bigquery:*
    if a.endswith(":*") or "*" in a:
        return True
    return False


def _is_unsafe_iam_resource(resource: str) -> bool:
    r = resource.strip()
    if r == "*" or r.endswith(":*") or r.endswith("/*"):
        return True
    return False


def validate_iam_policy(policy_json: str) -> dict[str, Any]:
    """Validate IAM/RBAC JSON policy structure & least-privilege compliance (fail closed)."""
    result: dict[str, Any] = {
        "validator": "iam_policy",
        "status": "PASS",
        "violations": [],
        "errors": [],
    }
    if not policy_json or not policy_json.strip():
        result["status"] = "FAIL"
        result["errors"].append("Empty IAM policy payload")
        return result

    try:
        data = json.loads(policy_json)
    except json.JSONDecodeError as exc:
        result["status"] = "FAIL"
        result["errors"].append(f"Invalid IAM JSON: {exc}")
        return result

    if not isinstance(data, dict):
        result["status"] = "FAIL"
        result["errors"].append(f"IAM policy root must be a JSON object, got {type(data).__name__}")
        return result

    has_bindings = "bindings" in data
    has_statements = "Statement" in data
    if not has_bindings and not has_statements:
        result["status"] = "FAIL"
        result["errors"].append("Unsupported IAM policy structure: missing 'bindings' or 'Statement'")
        return result

    if has_bindings:
        bindings = data["bindings"]
        if not isinstance(bindings, list) or not bindings:
            result["status"] = "FAIL"
            result["errors"].append("IAM 'bindings' must be a non-empty list")
            return result
        for idx, b in enumerate(bindings):
            if not isinstance(b, dict):
                result["errors"].append(f"IAM bindings[{idx}] must be an object, got {type(b).__name__}")
                continue
            roles = _normalize_str_list(b.get("role"), f"bindings[{idx}].role", result["errors"])
            resources = _normalize_str_list(b.get("resource"), f"bindings[{idx}].resource", result["errors"])
            if not roles:
                result["errors"].append(f"IAM bindings[{idx}] missing 'role'")
            for role in roles:
                if role.lower() in BROAD_GCP_ROLES or "*" in role:
                    result["violations"].append(f"Over-privileged binding role: {role}")
            for res in resources:
                if _is_unsafe_iam_resource(res):
                    result["violations"].append(f"Wildcard binding resource: {res}")

    if has_statements:
        statements = data["Statement"]
        if not isinstance(statements, list) or not statements:
            result["status"] = "FAIL"
            result["errors"].append("IAM 'Statement' must be a non-empty list")
            return result
        for idx, s in enumerate(statements):
            if not isinstance(s, dict):
                result["errors"].append(f"IAM Statement[{idx}] must be an object, got {type(s).__name__}")
                continue
            actions = _normalize_str_list(s.get("Action"), f"Statement[{idx}].Action", result["errors"])
            not_actions = _normalize_str_list(s.get("NotAction"), f"Statement[{idx}].NotAction", result["errors"])
            resources = _normalize_str_list(s.get("Resource"), f"Statement[{idx}].Resource", result["errors"])
            if not_actions:
                result["violations"].append(f"Statement[{idx}] uses broad NotAction: {not_actions}")
            if not actions:
                result["errors"].append(f"IAM Statement[{idx}] missing 'Action'")
            for act in actions:
                if _is_unsafe_iam_action(act):
                    result["violations"].append(f"Wildcard/broad IAM Action: {act}")
            for res in resources:
                if _is_unsafe_iam_resource(res):
                    result["violations"].append(f"Wildcard IAM Resource: {res}")

    if result["violations"]:
        result["errors"].extend(result["violations"])
    if result["errors"]:
        result["status"] = "FAIL"

    return result


def _canonical_known_entities(l1: Level1Result) -> set[str]:
    """Build explicit set of normalized known component IDs & bare path aliases (no free-text summaries)."""
    entities: set[str] = set()
    raw_items = (
        list(l1.affected_components)
        + list(l1.upstream_dependencies)
        + list(l1.downstream_dependencies)
        + ([l1.where_it_occurred] if l1.where_it_occurred else [])
    )
    for ev in l1.evidence_references:
        raw_items.extend(ev.entities)

    for item in raw_items:
        norm = item.strip().lower().replace("\\", "/")
        if not norm:
            continue
        entities.add(norm)
        if ":" in norm:
            after_colon = norm.split(":", 1)[1].strip()
            if after_colon:
                entities.add(after_colon)
                # Also allow repo-relative path like sql/orders_transform.sql from data-pipelines/sql/orders_transform.sql
                parts = after_colon.split("/")
                if len(parts) >= 2:
                    entities.add("/".join(parts[-2:]))
    return entities


def lint_safety(proposal: RemediationProposal, l1: Level1Result) -> dict[str, Any]:
    """Deterministic Safety Linter enforcing read-only, non-destructive, exact-entity proposals."""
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

        target_norm = proposal.target_component.strip().lower().replace("\\", "/")
        if not target_norm:
            errors.append("target_component cannot be empty or whitespace-only for mutating proposals")
        else:
            known = _canonical_known_entities(l1)
            target_bare = target_norm.split(":", 1)[1].strip() if ":" in target_norm else target_norm
            if target_norm not in known and target_bare not in known:
                errors.append(
                    f"Target component '{proposal.target_component}' not found in Level1Result metadata"
                )

    return {
        "validator": "safety_linter",
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
    }


def _extract_code_block(proposed_change: str) -> Optional[str]:
    """Extract raw code from fenced markdown block."""
    fenced = re.search(r"```[a-zA-Z0-9_-]*\s*\n(.*?)```", proposed_change, re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    return None


def _detect_required_domain(proposal: RemediationProposal) -> Optional[str]:
    target = proposal.target_component.strip().lower()
    if target.endswith(".sql") or "sql" in target:
        return "sql_readonly"
    if target.endswith(".py") or "dag" in target:
        return "python_dag"
    if target.endswith((".yaml", ".yml")) or "k8s" in target or "config" in target:
        return "yaml_config"
    if target.endswith(".json") or "iam" in target or "policy" in target or proposal.action_type == "PERMISSION_CHANGE":
        return "iam_policy"
    return None


def run_all_validators(
    proposal: RemediationProposal,
    l1: Level1Result,
    platform_dir: Optional[Path] = None,
) -> tuple[dict[str, Any], str]:
    """Run Safety Linter plus mandatory domain-specific read-only validators (fail closed)."""
    results: dict[str, Any] = {}
    safety = lint_safety(proposal, l1)
    results["safety_linter"] = safety

    if proposal.action_type in NON_MUTATING_ACTIONS:
        return results, safety["status"]

    domain = _detect_required_domain(proposal)
    snippet = _extract_code_block(proposal.proposed_change)
    db_path = (Path(platform_dir) / "db" / "warehouse.db") if platform_dir else None

    if domain is not None:
        if not snippet:
            results[domain] = {
                "validator": domain,
                "status": "FAIL",
                "errors": [f"Missing required fenced code block for {domain} validation"],
            }
        elif domain == "sql_readonly":
            results["sql_readonly"] = validate_sql_readonly(snippet, db_path=db_path)
        elif domain == "python_dag":
            results["python_dag"] = validate_python_dag(snippet)
        elif domain == "yaml_config":
            results["yaml_config"] = validate_yaml_config(snippet)
        elif domain == "iam_policy":
            results["iam_policy"] = validate_iam_policy(snippet)

    overall = "PASS" if all(v.get("status") == "PASS" for v in results.values()) else "FAIL"
    return results, overall
