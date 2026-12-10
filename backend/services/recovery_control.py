"""Self-Resolution Control (Addendum C.2).

Compares observed post-remediation recovery against the baseline-predicted
'no action' counterfactual trajectory from pre-remediation metrics, attributing
recovery to:
- ATTRIBUTABLE_TO_ACTION
- NATURAL_DECAY
- UNDETERMINED
"""
from __future__ import annotations

from typing import Any
import numpy as np


def evaluate_recovery_attribution(
    pre_history: list[dict[str, Any]],
    post_history: list[dict[str, Any]],
    metric_key: str = "cpu_percent",
) -> dict[str, Any]:
    pre_vals = [float(r[metric_key]) for r in pre_history if r.get(metric_key) is not None]
    post_vals = [float(r[metric_key]) for r in post_history if r.get(metric_key) is not None]

    if len(pre_vals) < 3 or len(post_vals) < 2:
        return {
            "metric": metric_key,
            "attribution": "UNDETERMINED",
            "reason": f"Insufficient pre/post samples ({len(pre_vals)} pre, {len(post_vals)} post) to isolate action effect.",
            "pre_mean": round(float(np.mean(pre_vals)), 2) if pre_vals else None,
            "observed_post_mean": round(float(np.mean(post_vals)), 2) if post_vals else None,
            "predicted_no_action_mean": None,
            "delta_vs_no_action": None,
        }

    # Fit damped trend on pre-action window to project the 'no-action' counterfactual
    w = min(len(pre_vals), 12)
    y = np.asarray(pre_vals[-w:], dtype=float)
    x = np.arange(w, dtype=float)
    slope, _ = np.polyfit(x, y, 1)
    damped_slope = float(slope) * 0.65
    anchor = float(y[-1])

    no_action_traj = [
        float(np.clip(anchor + damped_slope * (i + 1), 0.0, 100.0))
        for i in range(len(post_vals))
    ]
    pre_mean = float(np.mean(y))
    obs_post_mean = float(np.mean(post_vals))
    pred_no_action_mean = float(np.mean(no_action_traj))

    observed_drop = pre_mean - obs_post_mean
    no_action_drop = pre_mean - pred_no_action_mean
    # Positive gap means observed dropped MORE (recovered further) than no-action counterfactual
    delta_vs_no_action = pred_no_action_mean - obs_post_mean

    if observed_drop >= 10.0 and delta_vs_no_action >= 10.0:
        attribution = "ATTRIBUTABLE_TO_ACTION"
        reason = (
            f"Observed {metric_key} dropped by {observed_drop:.1f}% (post mean {obs_post_mean:.1f}%) "
            f"vs predicted no-action trajectory {pred_no_action_mean:.1f}% "
            f"(action gain {delta_vs_no_action:+.1f}%)."
        )
    elif no_action_drop >= 8.0 and abs(delta_vs_no_action) < 8.0:
        attribution = "NATURAL_DECAY"
        reason = (
            f"Pre-action trend was already decaying toward {pred_no_action_mean:.1f}%; "
            f"observed {obs_post_mean:.1f}% matches natural decay rather than remediation impact."
        )
    else:
        attribution = "UNDETERMINED"
        reason = (
            f"Observed {obs_post_mean:.1f}% vs no-action counterfactual {pred_no_action_mean:.1f}% "
            f"(gap {delta_vs_no_action:+.1f}%) is too small/noisy to attribute cleanly."
        )

    return {
        "metric": metric_key,
        "attribution": attribution,
        "reason": reason,
        "pre_mean": round(pre_mean, 2),
        "observed_post_mean": round(obs_post_mean, 2),
        "predicted_no_action_mean": round(pred_no_action_mean, 2),
        "observed_drop": round(observed_drop, 2),
        "delta_vs_no_action": round(delta_vs_no_action, 2),
    }
