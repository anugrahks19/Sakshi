# Third-Party Open-Source Attribution & Original Work Declaration (PS Rule 11 / FAQ Q73)

## Original Hackathon Contributions
All core components of **Sakshi** were designed and implemented from scratch during the FedEx–IITM SHAASTRA 2027 Hackathon:
- **Deterministic Blueprint-First L1 Engine (`src/sakshi/graph/`, `intake/`):** Schema-agnostic bundle normalizer, graph-aware alert coalescer, post-triage metric-corroborated false-alarm gate, composable Top-2 YAML playbook router, and multi-root-cause hypothesis scorer.
- **Security & Guardrail Layer (`src/sakshi/security/`, `ledger/`):** OS/DB-enforced read-only broker (`SQLite mode=ro` + `PRAGMA query_only=ON`, Git `--` guard), telemetry-safe PII scrubber with observability allowlist, universal payload+metadata prompt-injection firewall, and immutable SHA-256 Redacted Evidence Mirror with Observation Masking.
- **Two-Stage Grounding Verifiers (`src/sakshi/verifier/`):** Stage 1 deterministic citation + `ast`-only arithmetic verifier and Stage 2 full-ledger entailment & contradiction checker.
- **Level 2 Remediation, Fail-Closed Validators & Consent-Integrity UI (`src/sakshi/remediation/`, `renderer/`):** Level 2 Hard Gate, multi-domain read-only validators, transactional SQLite WAL HITL gate with authenticated Bearer tokens, and live unseen-incident Web UI.
- **Isolated Demo Platform & 14-Scenario Fault Injector (`demo_platform/`, `fault_injector/`, `playbooks/`):** All 9 failure-class playbooks + generic fallback, 14 isolated scenarios, and 70 automated unit/adversarial/E2E tests.

## Third-Party Open-Source Libraries Used
| Library | License | Purpose |
|---|---|---|
| **Pydantic v2** | MIT | Strict schema validation for contracts, playbooks, and Q59/Q60/Q47/Q78 outputs |
| **PyYAML** | MIT | Declarative YAML playbook parsing |
| **FastAPI** | MIT | Authenticated HITL Web UI and live investigation REST API |
| **Uvicorn** | BSD-3-Clause | ASGI server for local HITL dashboard |
| **SQLGlot** | MIT | Read-only SQL AST parsing and static mutation blocking |
| **HTTPX** | BSD-3-Clause | Optional Gemini / OpenAI / Ollama HTTP client & FastAPI test client |
| **Pytest** | MIT | Automated test suite (70 tests) |
| **Tailwind CSS (CDN)** | MIT | Styling for the minimal single-page HITL web interface |
