# OpsGenie-Lite Technical Report

## 1. Executive Summary
OpsGenie-Lite is an explainable, safety-first multi-agent AIOps platform built with **FastAPI**, **MongoDB** (with an interchangeable **MemoryStore**), **scikit-learn**, **LangGraph**, and **Next.js / Tailwind / Recharts**.

Every architectural decision enforces three core invariants:
1. **Strict REAL vs. SIMULATED separation**: Every machine, metric sample, alert, and incident carries `data_source = "REAL" | "SIMULATED"`.
2. **Honesty over fabrication**: Unavailable hardware sensors (such as VM temperatures) are reported as `"Sensor unavailable"` (`null`); insufficient historical windows abstain rather than guessing baselines or forecasts; synthetic benchmark metrics are explicitly labelled `SIMULATED`.
3. **Safety-by-default**: Real-machine remediation is locked (`OPERATING_MODE=observe`, `REAL_REMEDIATION_ENABLED=false`) and gated behind an allowlisted **Safety Engine**.

---

## 2. System Architecture (Phases 1–9)

```
+-----------------------+      +-------------------------+
| Windows Agent (psutil)|      | Ubuntu VM Agent (psutil)|
| - Local Redactor      |      | - Local Redactor        |
| - Host Machine ID     |      | - --host-machine-id     |
+-----------+-----------+      +------------+------------+
            |  HTTPS/HTTP + Bearer Token    | (VirtualBox Host-Only / Bridged)
            +---------------+---------------+
                            v
              +-------------+--------------+
              |   FastAPI Ingestion API    | <--- Data-Center Simulator (SIMULATED)
              +-------------+--------------+
                            |
        +-------------------+-------------------+
        v                                       v
+-------+--------+                     +--------+--------+
| Per-Machine    |                     | Alert Service   |
| Baseline +     |-------------------->| (Dedup + Auto-  |
| IsolationForest|                     |  Resolve)       |
+-------+--------+                     +--------+--------+
        |                                       |
        +-------------------+-------------------+
                            v
              +-------------+--------------+
              |  LangGraph 6-Agent Graph   |
              |  Monitoring -> Anomaly ->  |
              |  Correlation -> Root Cause |
              |  -> Remediation -> Cmdr    |
              +-------------+--------------+
                            |
                            v
              +-------------+--------------+
              |       Safety Engine        |
              |  observe|simulate|controlled
              +-------------+--------------+
                            |
                            v
              +-------------+--------------+
              | Next.js Dashboard + WS Live|
              +----------------------------+
```

---

## 3. Data Collection & Privacy (Phase 2)
- **Windows Agent** (`monitoring-agents/windows-agent/`) and **Ubuntu Agent** (`monitoring-agents/ubuntu-agent/`) collect aggregate CPU, RAM, disk, network delta rates, uptime, `load_avg_1m` (POSIX only), and top-5 CPU/memory processes via `psutil`.
- **Local Redaction** (`redactor.py`): Executes strictly on the client before HTTP transmission. Strips executable paths to basenames, masks user home paths, IPv4s, emails, and token patterns, and never reads `cmdline`, `environ`, `username`, `cwd`, or socket peer IPs.
- **VirtualBox Host-VM Awareness**: Ubuntu guests pass `--host-machine-id` so OpsGenie-Lite tracks `shares_resources_with` and never treats a guest VM as independent physical capacity.

---

## 4. Machine Learning & Research Features (Phases 3, 5, 6)
1. **Per-Machine Statistical Baselines** (`backend/ml/baseline.py`): Tracks per-feature mean, std, median, MAD, and p95. Requires `BASELINE_MIN_SAMPLES` (default 20) before marking `baseline_ready = true`.
2. **Per-Machine Isolation Forest** (`backend/ml/anomaly.py`): Trains `StandardScaler + IsolationForest` on 7 engineered features (`cpu_percent`, `ram_percent`, `disk_percent`, `net_sent_per_sec`, `net_recv_per_sec`, `cpu_delta`, `ram_delta`). Combines `decision_function` risk with baseline modified z-scores for explainable `feature_contributions`.
3. **Alert Lifecycle** (`backend/services/alerts.py`): Deduplicates recurring conditions by `(machine_id, dedup_key)` and auto-resolves alerts after consecutive clean readings.
4. **Short-Horizon Forecasting** (`backend/ml/predictor.py`): Damped linear trend + EWMA with 90% residual intervals across `+5m`, `+15m`, and `+30m` horizons; abstains below 12 samples.
5. **Honest Chronological Evaluation** (`backend/ml/evaluation.py`, `datasets/synthetic_benchmark.py`): Evaluates strictly out-of-sample across 6 labelled synthetic scenarios (`normal_diurnal`, `memory_leak`, `cpu_spike_storm`, `disk_fill`, `noisy_harmless`, `host_vm_contention`) with zero future leakage.
6. **Research Extensions** (`backend/services/research.py`):
   - **Concept Drift**: Population Stability Index (PSI) + standardized mean shift between reference and recent halves.
   - **Change-Point Localization**: Sliding-window mean-shift detector identifying fault onset timestamps.
   - **Abstention Calibration**: Explicitly flags low-sample uncertainty instead of producing false confidence.

---

## 5. Multi-Agent LangGraph Orchestration (Phase 4)
Six specialized agents collaborate via `backend/workflows/incident_graph.py`:
1. **Monitoring Agent**: Fetches authoritative machine health, active alerts, and host/VM topology.
2. **Anomaly Agent**: Runs Isolation Forest + baseline scoring and extracts top feature drivers.
3. **Correlation Agent**: Computes peer metric Pearson correlations and detects shared physical host/VM contention.
4. **Root Cause Agent**: Ranks causal hypotheses grounded in process lists, metrics, and correlations (with optional Groq LLM narrative synthesis when `GROQ_API_KEY` is configured).
5. **Remediation Agent**: Maps root cause to an allowlisted, reversible action and consults the Safety Engine.
6. **Commander Agent**: Assigns incident severity/status and emits an auditable 6-step `reasoning_trace`.

---

## 6. Data-Center Simulator & Safety Engine (Phase 7)
- **Simulator** (`backend/simulation/datacenter.py`): Simulates a 5-node tiered architecture (`sim-web-01`, `sim-api-01`, `sim-db-01`, `sim-cache-01`, `sim-worker-01`) with 5 injectable fault types including `cascading_db_slowdown`.
- **Safety Engine** (`backend/security/safety.py`): Enforces allowlisted actions only, host+VM blast-radius caps, mode checks (`observe` -> dry-run only; `simulate` -> simulated nodes only; `controlled` -> requires `REAL_REMEDIATION_ENABLED=true` + human approval), and full audit logging.

---

## 7. Known Limitations
- Synthetic evaluation benchmarks measure controlled fault shapes (`data_source="SIMULATED"`) and do not substitute for labelled production telemetry.
- In-memory rate limiting and WebSocket state are single-process prototypes; horizontal scaling would require Redis-backed state.
- Controlled real-machine remediation logs and dispatches allowlisted action descriptors rather than executing arbitrary host shell commands.
