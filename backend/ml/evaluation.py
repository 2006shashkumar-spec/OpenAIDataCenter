"""Honest chronological evaluation of ML anomaly detection and forecasting
on the labelled synthetic benchmark (zero future data leakage).
"""
from __future__ import annotations

from typing import Any
import numpy as np
from sklearn.metrics import roc_auc_score

from datasets.synthetic_benchmark import generate_labelled_benchmark
from .anomaly import PerMachineAnomalyDetector
from .predictor import forecast_metrics


def run_honest_evaluation(seed: int = 42) -> dict[str, Any]:
    """Evaluate IsolationForest+Baseline and forecasting chronologically."""
    episodes = generate_labelled_benchmark(seed=seed)

    y_true: list[int] = []
    y_pred: list[int] = []
    y_score: list[float] = []
    per_scenario: list[dict[str, Any]] = []
    lead_steps: list[int] = []

    forecast_errors_cpu: list[float] = []
    forecast_errors_ram: list[float] = []

    for ep in episodes:
        ep_id = ep["episode_id"]
        split = ep["train_split"]
        samples = ep["samples"]
        detector = PerMachineAnomalyDetector(min_samples=20, refit_every=1000)

        # Chronological prefix: model sees ONLY samples[:split] before evaluating samples[split:]
        history = list(samples[:split])
        ep_true: list[int] = []
        ep_pred: list[int] = []
        first_anom_pred_idx: int | None = None
        first_crit_idx: int | None = None

        for idx, sample in enumerate(samples[split:]):
            res = detector.evaluate(ep_id, sample, history)
            truth = 1 if sample["label_is_anomaly"] else 0
            pred = 1 if res["is_anomaly"] else 0
            score = float(res["anomaly_score"])

            y_true.append(truth)
            y_pred.append(pred)
            y_score.append(score)
            ep_true.append(truth)
            ep_pred.append(pred)

            if pred == 1 and truth == 1 and first_anom_pred_idx is None:
                first_anom_pred_idx = idx
            if (sample["cpu_percent"] >= 90 or sample["ram_percent"] >= 90 or sample["disk_percent"] >= 90) and first_crit_idx is None:
                first_crit_idx = idx

            # Evaluate short-horizon (1-step / 5-step) forecast error on clean sliding window
            if idx + 5 < len(samples[split:]):
                fc = forecast_metrics(history, horizons_minutes=(1,))
                if fc["ready"]:
                    target = samples[split + idx + 1]
                    if "cpu_percent" in fc["forecasts"]:
                        forecast_errors_cpu.append(
                            abs(fc["forecasts"]["cpu_percent"]["horizons"][0]["predicted"] - target["cpu_percent"])
                        )
                    if "ram_percent" in fc["forecasts"]:
                        forecast_errors_ram.append(
                            abs(fc["forecasts"]["ram_percent"]["horizons"][0]["predicted"] - target["ram_percent"])
                        )

            history.append(sample)

        if first_anom_pred_idx is not None and first_crit_idx is not None:
            lead_steps.append(max(0, first_crit_idx - first_anom_pred_idx))

        tp = sum(1 for t, p in zip(ep_true, ep_pred) if t == 1 and p == 1)
        fp = sum(1 for t, p in zip(ep_true, ep_pred) if t == 0 and p == 1)
        fn = sum(1 for t, p in zip(ep_true, ep_pred) if t == 1 and p == 0)
        tn = sum(1 for t, p in zip(ep_true, ep_pred) if t == 0 and p == 0)
        prec = tp / (tp + fp) if (tp + fp) else (1.0 if fn == 0 else 0.0)
        rec = tp / (tp + fn) if (tp + fn) else 1.0
        per_scenario.append(
            {
                "episode_id": ep_id,
                "evaluated_samples": len(ep_true),
                "positives": sum(ep_true),
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
                "precision": round(prec, 3),
                "recall": round(rec, 3),
                "fpr": round(fp / (fp + tn), 3) if (fp + tn) else 0.0,
            }
        )

    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    acc = (tp + tn) / len(y_true) if y_true else 0.0
    roc_auc = float(roc_auc_score(y_true, y_score)) if len(set(y_true)) == 2 else None

    return {
        "data_source": "SIMULATED",
        "evaluation_protocol": "Chronological train/test split (first 30 clean samples fit baseline+IsolationForest; remaining samples scored strictly out-of-sample)",
        "seed": seed,
        "total_evaluated_samples": len(y_true),
        "anomaly_detection": {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "accuracy": round(acc, 4),
            "false_positive_rate": round(fpr, 4),
            "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "mean_detection_lead_steps": round(float(np.mean(lead_steps)), 2) if lead_steps else 0.0,
        },
        "forecasting": {
            "cpu_mae": round(float(np.mean(forecast_errors_cpu)), 3) if forecast_errors_cpu else None,
            "cpu_rmse": round(float(np.sqrt(np.mean(np.square(forecast_errors_cpu)))), 3) if forecast_errors_cpu else None,
            "ram_mae": round(float(np.mean(forecast_errors_ram)), 3) if forecast_errors_ram else None,
            "ram_rmse": round(float(np.sqrt(np.mean(np.square(forecast_errors_ram)))), 3) if forecast_errors_ram else None,
        },
        "per_scenario": per_scenario,
        "limitations": [
            "Metrics are measured on labelled synthetic episodes (data_source=SIMULATED), not unlabelled production workloads.",
            "Real-world workloads can exhibit concept drift and seasonal shifts that require baseline recalibration (see Phase 6 drift detector).",
            "Temperature sensors are unavailable in VMs and excluded from synthetic fault labels.",
        ],
    }
