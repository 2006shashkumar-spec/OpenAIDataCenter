"""Per-machine statistical baselines (pure functions, no I/O).

Computes rolling mean, std, median, MAD, and p95 per metric for each machine
so anomalies are judged relative to that specific machine's normal behaviour.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import numpy as np

BASELINE_FEATURES = (
    "cpu_percent",
    "ram_percent",
    "disk_percent",
    "net_sent_per_sec",
    "net_recv_per_sec",
    "load_avg_1m",
)

DEFAULT_MIN_SAMPLES = 20
_STD_FLOOR = 1.0  # avoids exploding z-scores on near-constant series (e.g. disk %)


def compute_machine_baseline(
    history: list[dict[str, Any]],
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Build per-feature statistics from a machine's historical metric samples."""
    sample_count = len(history)
    features: dict[str, dict[str, float | int]] = {}

    for feat in BASELINE_FEATURES:
        vals = [float(row[feat]) for row in history if row.get(feat) is not None]
        if not vals:
            continue
        arr = np.asarray(vals, dtype=float)
        median = float(np.median(arr))
        mad_raw = float(np.median(np.abs(arr - median)))
        mad_scaled = max(mad_raw * 1.4826, _STD_FLOOR)
        features[feat] = {
            "count": int(arr.size),
            "mean": round(float(np.mean(arr)), 4),
            "std": round(max(float(np.std(arr)), _STD_FLOOR), 4),
            "median": round(median, 4),
            "mad": round(mad_scaled, 4),
            "p95": round(float(np.percentile(arr, 95)), 4),
            "min": round(float(np.min(arr)), 4),
            "max": round(float(np.max(arr)), 4),
        }

    return {
        "sample_count": sample_count,
        "min_samples": min_samples,
        "baseline_ready": sample_count >= min_samples,
        "computed_at": datetime.now(timezone.utc),
        "features": features,
    }


def score_against_baseline(sample: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a single metric sample against a machine's statistical baseline."""
    ready = bool(baseline.get("baseline_ready"))
    feat_stats = baseline.get("features", {})
    z_scores: dict[str, float] = {}
    deviations: list[dict[str, Any]] = []

    for feat, stats in feat_stats.items():
        val = sample.get(feat)
        if val is None:
            continue
        val_f = float(val)
        # Blend std and robust MAD so occasional historical spikes don't mask real anomalies
        scale = max(float(stats.get("std", _STD_FLOOR)), float(stats.get("mad", _STD_FLOOR)))
        z = (val_f - float(stats["mean"])) / scale
        z_round = round(float(z), 3)
        z_scores[feat] = z_round
        if abs(z_round) >= 2.5:
            deviations.append(
                {
                    "feature": feat,
                    "value": round(val_f, 3),
                    "baseline_mean": stats["mean"],
                    "baseline_p95": stats["p95"],
                    "z_score": z_round,
                }
            )

    deviations.sort(key=lambda d: abs(d["z_score"]), reverse=True)
    max_z = max((abs(v) for v in z_scores.values()), default=0.0)
    return {
        "baseline_ready": ready,
        "z_scores": z_scores,
        "max_abs_z": round(max_z, 3),
        "deviating_features": deviations,
    }
