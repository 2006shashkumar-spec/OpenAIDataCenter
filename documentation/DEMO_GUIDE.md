# OpsGenie-Lite Demo Guide

## Demo 1: Zero-Setup End-to-End Script (In-Memory)
Runs enrollment (Windows + linked Ubuntu VM), 22-tick simulator warmup, cascading DB fault injection, 6-agent LangGraph investigation, and Safety Engine verification:

```powershell
cd OpsGenie-Lite
python -m scripts.demo_e2e
```

## Demo 2: Honest Synthetic ML Benchmark
Runs chronological train/test evaluation across all 6 synthetic fault scenarios and writes `datasets/evaluation_report.json`:

```powershell
python -m scripts.run_evaluation
```

## Demo 3: Live Full-Stack Demo (Backend + Next.js Dashboard + Real Agents)
1. **Start Backend** (with `STORAGE_BACKEND=memory` or MongoDB running):
   ```powershell
   uvicorn backend.main:app --reload
   ```
2. **Start Frontend**:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:3000`.
3. **Start Windows Agent**:
   ```powershell
   cd monitoring-agents\windows-agent
   pip install -r requirements.txt
   python agent.py --url http://127.0.0.1:8000 --enrollment-key "<AGENT_ENROLLMENT_KEY>"
   ```
4. **Optional Ubuntu VirtualBox Agent**: Follow [virtualbox-networking.md](virtualbox-networking.md) to configure Host-Only networking (`192.168.56.1`) and link via `--host-machine-id`.
5. **Explore Dashboard Pages**:
   - `/` Overview (WebSocket live updates, `REAL` vs `SIMULATED` filter)
   - `/machines/<id>` Live Recharts telemetry, baseline table, forecast, drift & change-points
   - `/alerts` Filterable deduplicated alert inbox
   - `/incidents` 6-agent LangGraph reasoning trace & Safety Engine approval
   - `/simulator` Virtual 5-node data center, fault injection, and audit log
   - `/research` Chronological ML evaluation metrics
