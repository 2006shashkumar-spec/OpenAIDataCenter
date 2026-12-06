# OpsGenie-Lite

Explainable, safety-first multi-agent AIOps platform (Phases 1–9).

## Implemented Capabilities
- **Phase 1 — Foundation & Security**: FastAPI backend, MongoDB + TTL retention (and `MemoryStore` fallback), SHA-256 hashed agent tokens, enrollment key, dashboard `X-API-Key`, rate limiting, audit log, strict `data_source` (`REAL` vs `SIMULATED`), honest `"Sensor unavailable"` handling.
- **Phase 2 — Real Monitoring Agents**: `psutil` agents for [Windows](monitoring-agents/windows-agent/README.md) and [Ubuntu](monitoring-agents/ubuntu-agent/README.md) with local privacy redaction (`redactor.py`), VirtualBox `--host-machine-id` linking, and [VirtualBox Networking Guide](documentation/virtualbox-networking.md).
- **Phase 3 — ML Baselines & Alerting**: Per-machine rolling baselines (mean, std, median, MAD, p95), per-machine `IsolationForest`, deduplicated alerts, and hysteresis auto-resolution.
- **Phase 4 — LangGraph 6-Agent Orchestration**: `Monitoring -> Anomaly -> Correlation -> Root Cause -> Remediation -> Commander` workflow with explainable reasoning traces and optional Groq LLM narrative synthesis.
- **Phases 5–6 — Prediction, Evaluation & Research**: Damped trend + EWMA forecasting (`+5m/+15m/+30m`), chronological synthetic benchmark (`datasets/synthetic_benchmark.py`), concept drift detection (PSI), change-point localization, and low-sample abstention.
- **Phase 7 — Data-Center Simulator & Safety Engine**: 5-node virtual topology (`SIMULATED`) with fault injection (including `cascading_db_slowdown`) and allowlisted, blast-radius-checked Safety Engine (`observe | simulate | controlled`).
- **Phases 8–9 — Full Dashboard, WebSockets, Tests & Docs**: Multi-page Next.js/Tailwind/Recharts UI with `/ws/live` streaming, comprehensive pytest suite, [Technical Report](documentation/TECHNICAL_REPORT.md), and [Demo Guide](documentation/DEMO_GUIDE.md).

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
