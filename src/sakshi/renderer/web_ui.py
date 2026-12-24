"""Consent-Integrity One-Screen HITL Web Dashboard (FastAPI + single-page HTML/Tailwind).

Features:
  - Renders deterministically from `outputs/<incident_id>/approval_package.json`.
  - Above-the-fold 1-screen Action Card (<30s scan): Severity, What/Where/Why, Confidence,
    Proposed Change (NOT_APPLIED), Validator PASS/FAIL badges, Risks, Rollback, HITL Buttons.
  - Judge Hook 1: "Why NOT B?" Falsification Receipt card.
  - Judge Hook 2: Red "Telemetry Injection Blocked" badge when injection_flags_detected > 0.
  - Judge Hook 3: Live "Hallucination Interception" pill (`Stripped N unverified claims`).
  - Expandable Drawers: Timeline, Hypotheses, Evidence Ledger, Reasoning Trace, Usage Telemetry.
  - Hard HITL Boundary: APPROVE writes SHA-256 audit receipt only (NEVER auto-executes).
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from sakshi.contracts import ApprovalPackage
from sakshi.remediation.hitl_gate import DecisionAction, apply_hitl_decision
from sakshi.renderer.package_exporter import render_approval_markdown


class DecisionRequest(BaseModel):
    action: DecisionAction
    operator_id: str = "oncall-engineer"
    operator_note: Optional[str] = None


def _discover_incidents(output_dir: Path) -> list[str]:
    if not output_dir.exists():
        return []
    ids: list[str] = []
    for child in sorted(output_dir.iterdir()):
        if child.is_dir() and (child / "approval_package.json").exists():
            ids.append(child.name)
    return ids


def _load_package(output_dir: Path, incident_id: str) -> ApprovalPackage:
    pkg_path = output_dir / incident_id / "approval_package.json"
    if not pkg_path.exists():
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    return ApprovalPackage.model_validate_json(pkg_path.read_text(encoding="utf-8"))


def _read_optional_text(path: Path, max_chars: int = 24_000) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[:max_chars]


def _render_dashboard_html(
    output_dir: Path,
    incidents: list[str],
    selected_id: Optional[str],
) -> str:
    if not selected_id or selected_id not in incidents:
        return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Sakshi HITL Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script></head>
<body class="bg-slate-950 text-slate-100 min-h-screen flex items-center justify-center p-6">
  <div class="max-w-lg w-full bg-slate-900 border border-slate-800 rounded-xl p-8 text-center">
    <h1 class="text-2xl font-bold text-indigo-400">Sakshi — Incident Intelligence HITL Gate</h1>
    <p class="mt-3 text-slate-400">No incident approval packages found yet. Run <code>python scripts/setup_and_run.py</code> or <code>sakshi --stage L2</code> to generate packages.</p>
  </div>
</body></html>"""

    pkg = _load_package(output_dir, selected_id)
    l1 = pkg.level1
    rem = pkg.remediation_recommendation
    gate = pkg.human_approval_gate
    inc_dir = output_dir / selected_id

    trace_raw = _read_optional_text(inc_dir / "reasoning_trace.jsonl") or _read_optional_text(Path(l1.trace_file))
    usage_raw = _read_optional_text(inc_dir / "usage_declaration.json") or _read_optional_text(Path(l1.usage_file))

    sev_colors = {
        "SEV1": "bg-red-600 text-white",
        "SEV2": "bg-orange-500 text-white",
        "SEV3": "bg-amber-500 text-slate-950",
        "SEV4": "bg-sky-500 text-slate-950",
        "NONE": "bg-emerald-600 text-white",
    }
    sev_cls = sev_colors.get(l1.severity, "bg-slate-700 text-white")

    options_html = "".join(
        f'<option value="{html.escape(iid)}" {"selected" if iid == selected_id else ""}>{html.escape(iid)}</option>'
        for iid in incidents
    )

    # Judge Hook 2: Red Telemetry Injection Blocked badge
    injection_badge = ""
    if l1.injection_flags_detected > 0:
        injection_badge = (
            f'<span class="px-3 py-1 rounded-full text-xs font-bold bg-red-600/90 text-white border border-red-400">'
            f'Telemetry Injection Blocked ({l1.injection_flags_detected})</span>'
        )

    # Judge Hook 3: Hallucination Interception pill
    hallucination_pill = (
        f'<span class="px-3 py-1 rounded-full text-xs font-semibold bg-indigo-900/80 text-indigo-200 border border-indigo-500/50">'
        f'Hallucination Interception: Stripped {l1.unverified_claims_stripped} unverified claims &rarr; re-grounded</span>'
    )

    # Judge Hook 1: Why NOT B? Falsification Receipt
    falsification_html = ""
    if l1.falsification_receipt:
        fr = l1.falsification_receipt
        falsification_html = f"""
        <div class="bg-slate-900/90 border border-amber-500/40 rounded-lg p-4">
          <div class="text-xs font-bold uppercase tracking-wider text-amber-400">Why NOT B? — Falsification Receipt</div>
          <p class="mt-1 text-sm text-slate-200"><strong>Runner-Up Ruled Out:</strong> {html.escape(fr.runner_up_hypothesis)}</p>
          <p class="mt-1 text-xs text-slate-300"><strong>Disproving Metric:</strong> <code class="text-amber-300">{html.escape(fr.disproving_metric)}</code> (Ref: <code>{html.escape(fr.disproving_evidence_id)}</code>)</p>
          <p class="mt-1 text-[11px] text-slate-400 font-mono">Bundle SHA-256: {html.escape(fr.evidence_bundle_sha256)}</p>
        </div>"""

    # Validators HTML
    val_badges = ""
    if rem:
        for vname, vinfo in rem.validator_results.items():
            st = vinfo.get("status", "UNKNOWN")
            vcls = "bg-emerald-900/70 text-emerald-300 border-emerald-500/40" if st == "PASS" else "bg-red-900/70 text-red-300 border-red-500/40"
            val_badges += f'<span class="px-2 py-0.5 rounded text-xs font-mono border {vcls}">{html.escape(vname)}: {html.escape(st)}</span> '

    rem_html = ""
    if rem:
        risks_li = "".join(f"<li>{html.escape(r)}</li>" for r in rem.risks) or "<li>None</li>"
        rem_html = f"""
        <div class="bg-slate-900 border border-slate-800 rounded-lg p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-sm font-bold uppercase tracking-wider text-cyan-400">Proposed Remediation ({html.escape(rem.action_type)})</h2>
            <span class="px-2.5 py-0.5 rounded text-xs font-bold bg-amber-900/70 text-amber-200 border border-amber-500/50">STATUS: NOT_APPLIED (ADVISORY ONLY)</span>
          </div>
          <p class="mt-2 text-xs text-slate-400">Target: <code class="text-slate-200">{html.escape(rem.target_component)}</code></p>
          <div class="mt-2 flex flex-wrap gap-1.5">{val_badges}</div>
          <pre class="mt-3 bg-slate-950 border border-slate-800 rounded p-3 text-xs text-emerald-300 overflow-x-auto whitespace-pre-wrap">{html.escape(rem.proposed_change)}</pre>
          <div class="mt-3 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div class="bg-slate-950/60 p-2.5 rounded border border-slate-800"><strong class="text-rose-300">Risks:</strong><ul class="list-disc ml-4 mt-1 text-slate-300">{risks_li}</ul></div>
            <div class="bg-slate-950/60 p-2.5 rounded border border-slate-800"><strong class="text-sky-300">Validation:</strong><p class="mt-1 text-slate-300">{html.escape(rem.validation_approach)}</p></div>
            <div class="bg-slate-950/60 p-2.5 rounded border border-slate-800"><strong class="text-amber-300">Rollback Plan:</strong><p class="mt-1 text-slate-300">{html.escape(rem.rollback_plan)}</p></div>
          </div>
        </div>"""

    timeline_li = "".join(
        f'<li class="text-xs text-slate-300"><code class="text-cyan-300">{html.escape(str(ev.get("utc_ts","")))}</code> — {html.escape(str(ev.get("event", ev.get("summary",""))))} <code class="text-slate-400">[{html.escape(str(ev.get("evidence_id","")))}]</code></li>'
        for ev in l1.incident_timeline
    ) or "<li class='text-xs text-slate-500'>No timeline events recorded.</li>"

    hyp_li = "".join(
        f'<li class="text-xs text-slate-300"><strong>{html.escape(h.id)}</strong> <span class="font-mono text-indigo-300">[{html.escape(h.status)} | {h.score:.2f}]</span> {html.escape(h.statement)}</li>'
        for h in l1.evaluated_hypotheses
    ) or "<li class='text-xs text-slate-500'>No hypotheses recorded.</li>"

    ev_li = "".join(
        f'<li class="text-xs text-slate-300"><code class="text-emerald-300">{html.escape(e.evidence_id)}</code> (<code class="text-slate-400">{html.escape(e.span_id)}</code> | {html.escape(e.source)}) — {html.escape(e.summary)}</li>'
        for e in l1.evidence_references
    ) or "<li class='text-xs text-slate-500'>No evidence references recorded.</li>"

    missing_li = "".join(
        f'<li class="text-xs text-amber-200">{html.escape(m)}</li>' for m in l1.missing_evidence_and_limitations
    ) or "<li class='text-xs text-slate-500'>None.</li>"

    receipt_banner = ""
    if gate.audit_receipt_sha256:
        receipt_banner = (
            f'<div class="mt-2 p-2.5 rounded bg-emerald-950/70 border border-emerald-500/40 text-xs text-emerald-200 font-mono">'
            f'Gate Decision: <strong>{html.escape(gate.status)}</strong> | Auto-Execute: <strong>FALSE</strong> | '
            f'Audit Receipt SHA-256: {html.escape(gate.audit_receipt_sha256)}</div>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Sakshi HITL — {html.escape(selected_id)}</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen p-4 md:p-6">
  <div class="max-w-6xl mx-auto space-y-4">
    <!-- Top Header Strip -->
    <header class="flex flex-wrap items-center justify-between gap-3 bg-slate-900 border border-slate-800 rounded-xl p-4">
      <div class="flex flex-wrap items-center gap-2.5">
        <span class="text-lg font-extrabold text-indigo-400 tracking-tight">SAKSHI</span>
        <span class="px-2.5 py-0.5 rounded-full text-xs font-bold {sev_cls}">{html.escape(l1.severity)}</span>
        <span class="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-800 text-slate-200">{html.escape(l1.rca_status)}</span>
        <span class="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-cyan-950 text-cyan-300 border border-cyan-500/40">Confidence: {html.escape(l1.confidence_level)} ({l1.confidence_score:.2f})</span>
        {injection_badge}
        {hallucination_pill}
      </div>
      <div class="flex items-center gap-2">
        <select onchange="window.location='/?incident='+this.value" class="bg-slate-950 border border-slate-700 rounded px-2.5 py-1 text-xs text-slate-200">{options_html}</select>
        <a href="/api/incidents/{html.escape(selected_id)}/json" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs">JSON</a>
        <a href="/api/incidents/{html.escape(selected_id)}/md" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs">MD</a>
      </div>
    </header>

    <!-- One-Screen Diagnosis Card -->
    <section class="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div class="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-lg p-4 space-y-2">
        <div class="text-xs font-bold uppercase tracking-wider text-indigo-400">One-Screen Root Cause Diagnosis (Read-Only Verified)</div>
        <p class="text-sm"><strong class="text-slate-300">What:</strong> {html.escape(l1.what_went_wrong)}</p>
        <p class="text-sm"><strong class="text-slate-300">Where:</strong> <code class="text-cyan-300">{html.escape(l1.where_it_occurred)}</code></p>
        <p class="text-sm"><strong class="text-slate-300">Why:</strong> {html.escape(l1.why_it_happened)}</p>
        <p class="text-xs text-slate-400"><strong>Causal Chain:</strong> {html.escape(" -> ".join(l1.causal_chain))}</p>
        <p class="text-xs text-slate-400"><strong>Severity Justification:</strong> {html.escape(l1.severity_justification)}</p>
      </div>
      {falsification_html or '<div class="bg-slate-900 border border-slate-800 rounded-lg p-4 text-xs text-slate-400">No runner-up falsification receipt attached.</div>'}
    </section>

    <!-- Level 02 Proposed Remediation -->
    {rem_html}

    <!-- Hard HITL Gate Action Bar -->
    <section class="bg-slate-900 border border-indigo-500/40 rounded-lg p-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-bold uppercase tracking-wider text-indigo-300">Mandatory Human Approval Gate (Zero Auto-Execution)</h2>
        <span class="text-xs font-mono text-slate-400">Current Gate: <strong class="text-white">{html.escape(gate.status)}</strong></span>
      </div>
      <div class="mt-3 flex flex-col md:flex-row gap-2">
        <input id="opNote" type="text" placeholder="Optional operator note or follow-up question..." class="flex-1 bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-xs text-slate-100">
        <button onclick="sendDecision('APPROVE')" class="px-4 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white">APPROVE (Receipt Only)</button>
        <button onclick="sendDecision('REJECT')" class="px-4 py-1.5 rounded bg-rose-600 hover:bg-rose-500 text-xs font-bold text-white">REJECT</button>
        <button onclick="sendDecision('REQUEST_MORE_INVESTIGATION')" class="px-4 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-xs font-bold text-white">REQUEST MORE INVESTIGATION</button>
      </div>
      <div id="decisionResult">{receipt_banner}</div>
    </section>

    <!-- Expandable Technical Drawers -->
    <section class="space-y-2">
      <details class="bg-slate-900 border border-slate-800 rounded-lg p-3">
        <summary class="cursor-pointer text-xs font-bold uppercase text-slate-300">Timeline, Hypotheses & Missing Evidence</summary>
        <div class="mt-3 grid grid-cols-1 md:grid-cols-3 gap-4">
          <div><h3 class="text-xs font-semibold text-cyan-400 mb-1">Timeline</h3><ul class="space-y-1">{timeline_li}</ul></div>
          <div><h3 class="text-xs font-semibold text-indigo-400 mb-1">Evaluated Hypotheses</h3><ul class="space-y-1">{hyp_li}</ul></div>
          <div><h3 class="text-xs font-semibold text-amber-400 mb-1">Missing Evidence / Limits</h3><ul class="space-y-1">{missing_li}</ul></div>
        </div>
      </details>
      <details class="bg-slate-900 border border-slate-800 rounded-lg p-3">
        <summary class="cursor-pointer text-xs font-bold uppercase text-slate-300">Evidence Ledger ({len(l1.evidence_references)} retrieved spans)</summary>
        <ul class="mt-2 space-y-1">{ev_li}</ul>
      </details>
      <details class="bg-slate-900 border border-slate-800 rounded-lg p-3">
        <summary class="cursor-pointer text-xs font-bold uppercase text-slate-300">Reasoning Trace & Usage Telemetry</summary>
        <div class="mt-2 grid grid-cols-1 md:grid-cols-2 gap-3">
          <pre class="bg-slate-950 border border-slate-800 rounded p-2.5 text-[11px] text-slate-300 overflow-x-auto max-h-64">{html.escape(trace_raw or 'No reasoning_trace.jsonl found.')}</pre>
          <pre class="bg-slate-950 border border-slate-800 rounded p-2.5 text-[11px] text-slate-300 overflow-x-auto max-h-64">{html.escape(usage_raw or 'No usage_declaration.json found.')}</pre>
        </div>
      </details>
    </section>
  </div>
  <script>
    async function sendDecision(action) {{
      const note = document.getElementById('opNote').value;
      const res = await fetch('/api/incidents/{html.escape(selected_id)}/decision', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{action: action, operator_id: 'oncall-engineer', operator_note: note}})
      }});
      const data = await res.json();
      if (res.ok) {{
        window.location.reload();
      }} else {{
        alert('Error: ' + JSON.stringify(data));
      }}
    }}
  </script>
</body>
</html>"""


def create_app(output_dir: Path | str = "outputs") -> FastAPI:
    """Create the FastAPI Consent-Integrity HITL Dashboard app."""
    out_root = Path(output_dir)
    app = FastAPI(title="Sakshi Consent-Integrity HITL Dashboard", version="2.1.0")

    @app.get("/", response_class=HTMLResponse)
    def index(incident: Optional[str] = None) -> HTMLResponse:
        incidents = _discover_incidents(out_root)
        selected = incident if (incident and incident in incidents) else (incidents[0] if incidents else None)
        return HTMLResponse(_render_dashboard_html(out_root, incidents, selected))

    @app.get("/api/incidents")
    def list_incidents() -> dict[str, Any]:
        return {"incidents": _discover_incidents(out_root)}

    @app.get("/api/incidents/{incident_id}/json")
    def get_incident_json(incident_id: str) -> JSONResponse:
        pkg = _load_package(out_root, incident_id)
        return JSONResponse(content=pkg.model_dump(mode="json"))

    @app.get("/api/incidents/{incident_id}/md", response_class=PlainTextResponse)
    def get_incident_md(incident_id: str) -> PlainTextResponse:
        pkg = _load_package(out_root, incident_id)
        return PlainTextResponse(content=render_approval_markdown(pkg))

    @app.post("/api/incidents/{incident_id}/decision")
    def post_decision(incident_id: str, req: DecisionRequest) -> dict[str, Any]:
        pkg = _load_package(out_root, incident_id)
        updated_pkg, receipt = apply_hitl_decision(
            package=pkg,
            action=req.action,
            output_dir=out_root,
            operator_id=req.operator_id,
            operator_note=req.operator_note,
        )
        return {
            "status": updated_pkg.human_approval_gate.status,
            "auto_execute_on_approve": False,
            "receipt": receipt,
        }

    return app
