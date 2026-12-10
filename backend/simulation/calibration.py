"""Simulator Calibration Ledger (Addendum C.5).

Stores predicted vs. measured outcomes per remediation action type, computes
calibration error (MAE), reduces rehearsal trust when error rises, and tightens
the allowed risk budget. High model confidence NEVER overrides a Safety rule.
"""
from __future__ import annotations

from typing import Any
import numpy as np

from ..database.store import utcnow

# Expected metric delta (negative = reduction) predicted by the rehearsal model
ACTION_PREDICTED_DELTA: dict[str, tuple[str, float]] = {
    "inspect_only": ("cpu_percent", 0.0),
    "clear_temp_cache": ("ram_percent", -14.0),
    "rotate_logs": ("disk_percent", -22.0),
    "throttle_batch_job": ("cpu_percent", -42.0),
    "restart_noncritical_service": ("ram_percent", -30.0),
    "scale_worker_pool": ("cpu_percent", -28.0),
    "quarantine_noisy_pod": ("cpu_percent", -48.0),
}


def record_action_calibration(
    store: Any,
    action_id: str,
    machine_id: str,
    pre_value: float,
    post_value: float,
    metric_key: str | None = None,
) -> dict[str, Any]:
    default_metric, pred_delta = ACTION_PREDICTED_DELTA.get(action_id, ("cpu_percent", -20.0))
    metric = metric_key or default_metric
    measured_delta = round(float(post_value) - float(pre_value), 2)
    abs_err = round(abs(measured_delta - pred_delta), 2)
    entry = {
        "timestamp": utcnow(),
        "action_id": action_id,
        "machine_id": machine_id,
        "metric": metric,
        "pre_value": round(float(pre_value), 2),
        "post_value": round(float(post_value), 2),
        "predicted_delta": pred_delta,
        "measured_delta": measured_delta,
        "absolute_error": abs_err,
    }
    store.insert_calibration(entry)
    store.audit_log(
        "calibration-ledger",
        "calibration_recorded",
        {"action_id": action_id, "machine_id": machine_id, "abs_error": abs_err},
    )
    return entry


def get_calibration_summary(store: Any) -> dict[str, Any]:
    rows = store.list_calibrations(limit=200)
    if not rows:
        return {
            "total_records": 0,
            "overall_mae": None,
            "rehearsal_trust": 0.5,
            "tightened_risk_budget": "LOW",
            "safety_override_allowed": False,
            "note": "No post-remediation calibration measurements yet; risk budget tightened to LOW.",
            "by_action": {},
        }

    by_action: dict[str, Any] = {}
    grouped: dict[str, list[float]] = {}
    for r in rows:
        grouped.setdefault(r["action_id"], []).append(float(r["absolute_error"]))

    all_errors = [float(r["absolute_error"]) for r in rows]
    overall_mae = round(float(np.mean(all_errors)), 2)
    trust = round(max(0.15, min(0.95, 1.0 - (overall_mae / 60.0))), 3)
    budget = "LOW" if (overall_mae > 18.0 or len(rows) < 2) else "MEDIUM"

    for act, errs in grouped.items():
        act_mae = round(float(np.mean(errs)), 2)
        act_trust = round(max(0.15, min(0.95, 1.0 - (act_mae / 60.0))), 3)
        by_action[act] = {
            "count": len(errs),
            "mae": act_mae,
            "rehearsal_trust": act_trust,
            "allowed_risk_budget": "LOW" if (act_mae > 18.0 or len(errs) < 2) else "MEDIUM",
        }

    return {
        "total_records": len(rows),
        "overall_mae": overall_mae,
        "rehearsal_trust": trust,
        "tightened_risk_budget": budget,
        "safety_override_allowed": False,
        "note": "Higher prediction error lowers rehearsal trust and tightens the risk budget. Never overrides Safety Engine rules.",
        "by_action": by_action,
    }
