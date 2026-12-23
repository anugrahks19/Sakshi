"""Graph-aware alert storm coalescer (time_window AND dependency_graph_connectivity).

Groups correlated alerts into a single incident cluster, identifies the most upstream
origin candidate on the lineage graph, and degrades gracefully to timestamp correlation
when no dependency graph is supplied.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _parse_utc(ts: str) -> float:
    if not ts:
        return 0.0
    try:
        cleaned = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).astimezone(timezone.utc).timestamp()
    except ValueError:
        return 0.0


@dataclass
class CoalescedIncident:
    primary_component: str
    origin_candidates: list[str] = field(default_factory=list)
    grouped_alerts: list[dict[str, Any]] = field(default_factory=list)
    dropped_unrelated_alerts: int = 0
    graph_connected: bool = False


def coalesce_alerts(
    alerts: list[dict[str, Any]],
    dependency_graph: dict[str, Any],
    time_window_sec: float = 1800.0,
) -> CoalescedIncident:
    """Group related alerts by time proximity AND graph connectivity; rank upstream origins."""
    if not alerts:
        return CoalescedIncident(primary_component="unknown_component")

    sorted_alerts = sorted(alerts, key=lambda a: _parse_utc(str(a.get("utc_ts", ""))))
    edges = dependency_graph.get("edges", []) if isinstance(dependency_graph, dict) else []

    adj_undirected: dict[str, set[str]] = {}
    adj_downstream: dict[str, set[str]] = {}
    adj_upstream: dict[str, set[str]] = {}
    for edge in edges:
        src = str(edge.get("from", edge.get("source", "")))
        dst = str(edge.get("to", edge.get("target", "")))
        if src and dst:
            adj_undirected.setdefault(src, set()).add(dst)
            adj_undirected.setdefault(dst, set()).add(src)
            adj_downstream.setdefault(src, set()).add(dst)
            adj_upstream.setdefault(dst, set()).add(src)

    def _reachable(a: str, b: str) -> bool:
        if a == b:
            return True
        if not adj_undirected:
            return True  # Graceful degradation when no lineage graph exists
        seen = {a}
        queue = [a]
        while queue:
            curr = queue.pop(0)
            for nxt in adj_undirected.get(curr, set()):
                if nxt == b:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return False

    anchor = sorted_alerts[0]
    anchor_ts = _parse_utc(str(anchor.get("utc_ts", "")))
    anchor_comp = str(anchor.get("component", "unknown_component"))

    grouped: list[dict[str, Any]] = [anchor]
    unrelated = 0
    for alert in sorted_alerts[1:]:
        ts = _parse_utc(str(alert.get("utc_ts", "")))
        comp = str(alert.get("component", "unknown_component"))
        in_window = (anchor_ts == 0.0 or ts == 0.0) or abs(ts - anchor_ts) <= time_window_sec
        if in_window and _reachable(anchor_comp, comp):
            grouped.append(alert)
        else:
            unrelated += 1

    # Identify upstream-most alerted component (smallest number of alerted ancestors)
    alerted_comps = list(dict.fromkeys(str(a.get("component", "unknown_component")) for a in grouped))

    def _alerted_ancestors(comp: str) -> int:
        if not adj_upstream:
            return 0
        seen: set[str] = set()
        queue = list(adj_upstream.get(comp, set()))
        while queue:
            curr = queue.pop(0)
            if curr in seen:
                continue
            seen.add(curr)
            queue.extend(adj_upstream.get(curr, set()))
        return sum(1 for c in alerted_comps if c != comp and c in seen)

    ranked = sorted(alerted_comps, key=lambda c: (_alerted_ancestors(c), alerted_comps.index(c)))
    return CoalescedIncident(
        primary_component=ranked[0],
        origin_candidates=ranked,
        grouped_alerts=grouped,
        dropped_unrelated_alerts=unrelated,
        graph_connected=bool(edges),
    )
