# OpsGenie-Lite

Explainable, safety-first multi-agent AIOps platform (Phases 1–9).

## Implemented Capabilities
- **Phase 1 — Foundation & Security**: FastAPI backend, MongoDB + TTL retention (and `MemoryStore` fallback), SHA-256 hashed agent tokens, enrollment key, dashboard `X-API-Key`, rate limiting, audit log, strict `data_source` (`REAL` vs `SIMULATED`), honest `"Sensor unavailable"` handling.
- **Phase 2 — Real Monitoring Agents**: `psutil` agents for [Windows](monitoring-agents/windows-agent/README.md) and [Ubuntu](monitoring-agents/ubuntu-agent/README.md) with local privacy redaction (`redactor.py`), local JSONL egress audit logs, restricted token permissions, Ubuntu `service_status`, VirtualBox `--host-machine-id` linking, and [VirtualBox Networking Guide](documentation/virtualbox-networking.md).
- **Phase 3 — ML Baselines, Contention & Alerting**: Per-machine rolling baselines (mean, std, median, MAD, p95), per-machine `IsolationForest`, host-guest contention attribution, deduplicated alerts, and hysteresis auto-resolution.
- **Phase 4 — LangGraph 7-Agent Orchestration & Grounding**: `Monitoring -> Anomaly -> Correlation -> Root Cause -> Falsifier (Information-Gain) -> Remediation -> Commander` workflow with deterministic Evidence-Grounding Verifier and optional Groq LLM narrative synthesis.
- **Phases 5–6 — Prediction, Self-Resolution Control, Calibration & Research**: Damped trend + EWMA forecasting (`+5m/+15m/+30m`), chronological synthetic + simulator ground-truth benchmark (`datasets/synthetic_benchmark.py`), abstention scoring, Self-Resolution Control, Simulator Calibration Ledger, PSI concept drift detection, and change-point localization.
- **Phase 7 — Data-Center Simulator, Cut Point & Safety Engine**: 5-node virtual topology (`SIMULATED`) with fault injection (including `cascading_db_slowdown`), Failure-Chain Cut Point solver, and allowlisted, blast-radius-checked Safety Engine (`observe | simulate | controlled`).
- **Phases 8–9 — Full Dashboard, WebSockets, Tests & Docs**: Multi-page Next.js/Tailwind/Recharts UI (`/`, `/machines/[id]`, `/alerts`, `/incidents`, `/simulator`, `/research`, `/settings`) with `/ws/live` streaming, 27-test pytest suite, [Technical Report](documentation/TECHNICAL_REPORT.md) (including Section 19 Prior-Art Comparison Table), and [Demo Guide](documentation/DEMO_GUIDE.md).

## Setup (Windows PowerShell)
```powershell
cd OpsGenie-Lite
copy .env.example .env          # edit DASHBOARD_API_KEY and AGENT_ENROLLMENT_KEY
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```
Run backend: `uvicorn backend.main:app --reload` (API docs at `http://127.0.0.1:8000/docs`).

Run frontend:
```powershell
cd frontend
copy .env.local.example .env.local   # set NEXT_PUBLIC_DASHBOARD_API_KEY to match DASHBOARD_API_KEY
npm install
npm run dev                          # http://localhost:3000
```

Run tests & evaluation:
```powershell
pytest backend/tests -v
python -m scripts.run_evaluation
python -m scripts.demo_e2e
```
