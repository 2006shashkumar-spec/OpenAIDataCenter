# OpsGenie-Lite Technical Report

## 1. Executive Summary & Positioning
OpsGenie-Lite is an explainable, safety-first multi-agent AIOps platform built with **FastAPI**, **MongoDB** (with an interchangeable **MemoryStore**), **scikit-learn**, **LangGraph**, and **Next.js / Tailwind / Recharts**.

> [!IMPORTANT]
> **Novelty & Framing Statement**: Counterfactual rehearsal, post-action recovery verification, and autonomous hypothesis-driven root-cause analysis are **established ideas, re-implemented and measured in a reproducible small-scale lab** (prior art includes GuardedAct, Datadog Bits AI SRE, digital-twin SOC/TwinSOC architectures, and incident-guardrails platforms). OpsGenie-Lite makes **no claim of worldwide novelty**; its contribution is an integrated, measured, privacy-aware implementation combining real Windows/Ubuntu VirtualBox monitoring with a fault-injection data-center simulator and deterministic verification controls.

Every architectural decision enforces three core invariants:
1. **Strict `REAL` vs. `SIMULATED` separation**: Every machine, metric sample, alert, and incident carries `data_source = "REAL" | "SIMULATED"`.
2. **Honesty over fabrication**: Unavailable hardware sensors (such as VM temperatures) are reported as `"Sensor unavailable"` (`null`); insufficient historical windows abstain rather than guessing; unmeasured metrics are explicitly marked `"not measured"`.
3. **Safety-by-default**: Real-machine remediation is locked (`OPERATING_MODE=observe` or `simulate`, `REAL_REMEDIATION_ENABLED=false`) and gated behind an allowlisted **Safety Engine**.

---

## 2. System Architecture & Experimental Features (C.1–C.8)
1. **Evidence-Grounding Verifier (`backend/services/evidence_verifier.py`)**: Every hypothesis and reasoning-trace step must cite stored `evidence_id`s (`ev-met-*`, `ev-ano-*`, `ev-al-*`, `ev-cor-*`, `ev-chk-*`, or registered machine/alert IDs). A deterministic checker rejects uncited or unresolvable IDs and computes `hallucinated_evidence_rate`.
2. **Self-Resolution Control (`backend/services/recovery_control.py`)**: Compares observed post-remediation recovery against the baseline-predicted "no-action" counterfactual trajectory (`ATTRIBUTABLE_TO_ACTION`, `NATURAL_DECAY`, or `UNDETERMINED`).
3. **Information-Gain Investigation & Falsifier Agent (`backend/agents/falsifier_agent.py`)**: Scores candidate safe read-only checks by hypothesis entropy separation, runs the highest-gain checks, and actively attempts to disprove the #1 root-cause hypothesis (`SURVIVED_FALSIFICATION` vs `FALSIFIED`).
4. **Host-Guest Contention Attribution (`backend/services/contention.py`)**: Correlates Ubuntu VirtualBox VM slowdown with Windows host load and top host processes to detect noisy-neighbour effects while explicitly stating that the VM shares its host's physical resources.
5. **Simulator Calibration Ledger (`backend/simulation/calibration.py`)**: Records predicted vs. measured post-action deltas per action type, lowers rehearsal trust as MAE increases, and tightens the risk budget (`LOW` vs `MEDIUM`). High model confidence **never** overrides a Safety Engine rule.
6. **Failure-Chain Cut Point (`backend/simulation/cut_point.py`)**: Computes the lowest-risk intervention on the simulated service dependency graph that disconnects active cascading faults and lists protected downstream nodes.
7. **Local Redaction & Egress Audit (`redactor.py`, `agent.py`, `/settings`)**: Both Windows and Ubuntu agents redact paths, secrets, IPv4s, and emails locally, write a local JSONL egress audit log, restrict token file permissions (`0600` on Ubuntu, `icacls` on Windows), and report transmitted field names to the **Settings & Security** page.
8. **Abstention Scoring (`backend/ml/evaluation.py`)**: Explicitly evaluates whether the system abstains (`NO_DATA`, `OFFLINE`, `ready=False`, `abstention=True`) when evidence is insufficient rather than guessing.

---

## 3. Observed Evaluation Results (All Synthetic / Simulator Data: `data_source = "SIMULATED"`)
Measured directly via `python -m scripts.run_evaluation` (seed `42`, chronological split with zero future leakage + Data-Center Simulator fault injection ground truth):

| Metric | Observed Value | Scope / Notes |
| --- | --- | --- |
| Anomaly Detection Precision / Recall / F1 | **79.41% / 100.0% / 88.52%** | 300 out-of-sample synthetic points (ROC-AUC **0.9705**) |
| Anomaly Detection FPR (ML) | **14.58%** | Compared on same 300 points |
| Threshold-Only Baseline (Precision / Recall / F1 / FPR) | **100.0% / 63.89% / 77.97% / 0.0%** | Threshold misses early gradual memory/disk leaks |
| Mean Detection Lead Time | **11.75 steps** | Steps before critical threshold breach |
| Root-Cause Top-1 / Top-3 Accuracy | **80.0% (4/5) / 100.0% (5/5)** | Simulator fault-injection ground truth; Falsifier flagged `network_congestion` misranking (`cpu_saturation` top-1) |
| Hallucinated-Evidence Rate | **0.0%** (adversarial fake ID caught: **True**) | Measured over all 5 simulated fault investigations |
| Abstention Correctness | **100.0% (6/6)** | Verified across low-evidence vs sufficient-evidence cases |
| Simulator Prediction Error (MAE) | **15.8%** (rehearsal trust **0.737**) | Measured across 5 simulated remediations in Calibration Ledger |
| Forecasting MAE (CPU / RAM) | **8.31% / 3.125%** | 1-step chronological sliding-window error |
| Production Fleet Ground-Truth Accuracy | **not measured** | Real laptop telemetry is unlabelled |
| Live MongoDB Persistence Benchmark | **not measured** | MongoDB was not running on `127.0.0.1:27017` during local verification |

---

## 19. Prior-Art Comparison Table (Retrieved Sources & Honesty Labels)
Built from sources retrieved via web search (`GuardedAct` via arXiv/Semantic Scholar, `Datadog Bits AI SRE` via Datadog docs, `AI Incident Guard` via Ekara/ip-label, and `Security Digital Twin / TwinSOC` literature). Any specific claim not directly verified in retrieved source text is marked **`unverified`**.

| System / Framework | Core Mechanism (from retrieved sources) | Hypothesis & Falsification | Pre-Action Simulation / Guardrails | Post-Action Attribution / Calibration | Local Redaction & Egress Audit | Scope & Verification Status |
| --- | --- | --- | --- | --- | --- | --- |
| **GuardedAct** (arXiv / Semantic Scholar) | Sandbox-first AI remediation middleware generating candidate fixes and simulating blast radius in a digital twin before execution | Candidate generation from diagnosis report; explicit falsifier agent **unverified** | Sandbox digital-twin simulation + blast-radius risk label + rollback-confidence gate | Post-action counterfactual decay control **unverified** | Local agent egress audit **unverified** | Academic framework; specific internal benchmarks **unverified** |
| **Datadog Bits AI SRE** (Datadog docs) | Autonomous SRE agent building a Hypothesis Tree over APM, logs, metrics, and RUM; iteratively tests and marks inconclusive gaps | **Yes** — iterative hypothesis tree actively confirms or invalidates paths + Agent Trace View | Autonomous Ops guardrails & collaboration handoffs; counterfactual simulator calibration ledger **unverified** | Post-action recovery attribution **unverified** | SaaS telemetry pipeline; local laptop/VM egress log **unverified** | Commercial SaaS platform; proprietary Scout model details **unverified** |
| **AI Incident Guard / Ekara** (ip-label / DEM) | DEM + AIOps pre-qualification guardrails filtering alert noise before remediation | Root-cause correlation across DEM/logs; formal falsifier agent **unverified** | Pre-qualification guardrails preventing premature script execution | Self-resolution counterfactual decay control **unverified** | Endpoint local redaction log **unverified** | Commercial DEM product; internal algorithm details **unverified** |
| **TwinSOC / Security Digital Twin** (security DT literature) | Dynamic security replica mirroring topology, SBOMs, and vulnerabilities to test WAF/patch defenses safely offline | Security reachability & exploitability modeling; AI root-cause falsifier **unverified** | Offline defense/patch validation & blast-radius mapping on twin | Simulator prediction error ledger **unverified** | Endpoint privacy redaction **unverified** | Security/cyber-physical concept; specific single-paper implementation **unverified** |
| **OpsGenie-Lite (This Lab)** | Integrated FastAPI + LangGraph 7-agent workflow + `psutil` Windows/Ubuntu agents + 5-node simulator | **Yes** — Information-Gain selector + deterministic Falsifier agent + Evidence Verifier (`0.0%` hallucinated IDs in test set) | **Yes** — Safety Engine (`observe \| simulate \| controlled`), Failure-Chain Cut Point, Calibration Ledger | **Yes** — Self-Resolution Control (`ATTRIBUTABLE_TO_ACTION` / `NATURAL_DECAY` / `UNDETERMINED`) + Calibration MAE (`15.8%`) | **Yes** — Local `redactor.py` + JSONL egress log + `/settings` UI | Reproducible small-scale lab; measured on synthetic/simulator ground truth (`REAL` production accuracy **not measured**) |
