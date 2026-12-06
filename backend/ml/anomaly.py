"""Per-machine Isolation Forest + baseline anomaly detection.

Never pretends an ML model is trained when sample_count < min_samples:
falls back cleanly to rule-based scoring until enough per-machine history exists.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from .baseline import DEFAULT_MIN_SAMPLES, compute_machine_baseline, score_against_baseline
from ..services.health import score_metrics


def _extract_feature_matrix(history: list[dict[str, Any]]) -> np.ndarray:
    """Convert chronological metric history into a numeric feature matrix."""
    rows: list[list[float]] = []
    prev_cpu: Optional[float] = None
    prev_ram: Optional[float] = None
    for row in history:
        cpu = float(row.get("cpu_percent") or 0.0)
        ram = float(row.get("ram_percent") or 0.0)
        disk = float(row.get("disk_percent") or 0.0)
        net_s = float(row.get("net_sent_per_sec") or 0.0)
        net_r = float(row.get("net_recv_per_sec") or 0.0)
        d_cpu = 0.0 if prev_cpu is None else cpu - prev_cpu
        d_ram = 0.0 if prev_ram is None else ram - prev_ram
        prev_cpu, prev_ram = cpu, ram
        rows.append([cpu, ram, disk, net_s, net_r, d_cpu, d_ram])
    return np.asarray(rows, dtype=float)


def _extract_sample_vector(
    sample: dict[str, Any], prev_sample: Optional[dict[str, Any]]
) -> np.ndarray:
    cpu = float(sample.get("cpu_percent") or 0.0)
    ram = float(sample.get("ram_percent") or 0.0)
    disk = float(sample.get("disk_percent") or 0.0)
    net_s = float(sample.get("net_sent_per_sec") or 0.0)
    net_r = float(sample.get("net_recv_per_sec") or 0.0)
    d_cpu = 0.0 if prev_sample is None else cpu - float(prev_sample.get("cpu_percent") or cpu)
    d_ram = 0.0 if prev_sample is None else ram - float(prev_sample.get("ram_percent") or ram)
    return np.asarray([[cpu, ram, disk, net_s, net_r, d_cpu, d_ram]], dtype=float)


@dataclass
class _CachedModel:
    scaler: RobustScaler
    forest: IsolationForest
    baseline: dict[str, Any]
    trained_samples: int


class PerMachineAnomalyDetector:
    """Maintains per-machine IsolationForest + reference baseline state."""

    def __init__(
        self,
        min_samples: int = DEFAULT_MIN_SAMPLES,
        refit_every: int = 50,
        contamination: float = 0.03,
    ) -> None:
        self.min_samples = min_samples
        self.refit_every = refit_every
        self.contamination = contamination
        self._models: dict[str, _CachedModel] = {}

    def invalidate(self, machine_id: str) -> None:
        self._models.pop(machine_id, None)

    def _fit_if_needed(self, machine_id: str, train_history: list[dict[str, Any]]) -> Optional[_CachedModel]:
        n = len(train_history)
        if n < self.min_samples:
            return None
        cached = self._models.get(machine_id)
        if cached is not None and (n - cached.trained_samples) < self.refit_every:
            return cached
        # Anchor model + baseline to the reference window (avoiding immediate self-poisoning on leaks)
        ref_window = train_history[: max(self.min_samples, min(n, 60))]
        X = _extract_feature_matrix(ref_window)
        scaler = RobustScaler()
        Xs = scaler.fit_transform(X)
        forest = IsolationForest(
            n_estimators=100,
            contamination=self.contamination,
            random_state=42,
        )
        forest.fit(Xs)
        baseline = compute_machine_baseline(ref_window, self.min_samples)
        cached = _CachedModel(scaler=scaler, forest=forest, baseline=baseline, trained_samples=n)
        self._models[machine_id] = cached
        return cached

    def evaluate(
        self,
        machine_id: str,
        sample: dict[str, Any],
        history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score `sample` using per-machine baseline + Isolation Forest (or fallback)."""
        prior = history[:-1] if history and history[-1] is sample else history
        train_slice = prior if len(prior) >= self.min_samples else history
        cached = self._fit_if_needed(machine_id, train_slice)
        rule_score, rule_status, rule_reasons = score_metrics(sample)

        if cached is None:
            baseline = compute_machine_baseline(history, self.min_samples)
            base_eval = score_against_baseline(sample, baseline)
            is_anom = rule_status in ("WARNING", "CRITICAL")
            return {
                "machine_id": machine_id,
                "detector_mode": "rule_fallback",
                "baseline_ready": False,
                "sample_count": len(history),
                "min_samples": self.min_samples,
                "is_anomaly": is_anom,
                "anomaly_score": round((100 - rule_score) / 100.0, 4),
                "raw_decision_score": None,
                "z_scores": base_eval["z_scores"],
                "max_abs_z": base_eval["max_abs_z"],
                "feature_contributions": {},
                "reasons": rule_reasons or [
                    f"Collecting baseline ({len(history)}/{self.min_samples} samples); rule thresholds OK"
                ],
                "baseline": baseline,
            }

        baseline = cached.baseline
        base_eval = score_against_baseline(sample, baseline)
        prev_sample = prior[-1] if prior else None

        vec = _extract_sample_vector(sample, prev_sample)
        vec_s = cached.scaler.transform(vec)
        raw_decision = float(cached.forest.decision_function(vec_s)[0])
        # Liu et al. (2008) raw Isolation Forest score in [0, 1], typically [0.38, 0.65] for small windows
        if_raw = float(min(1.0, max(0.0, -cached.forest.score_samples(vec_s)[0])))
        if_norm = float(min(1.0, max(0.0, (if_raw - 0.38) / 0.25)))
        z_norm = math.tanh(base_eval["max_abs_z"] / 5.0)
        risk_score = round(0.55 * if_norm + 0.45 * z_norm, 4)
        pred = int(cached.forest.predict(vec_s)[0])  # -1 anomaly, +1 normal

        # Compute normalized per-feature z-score contributions for explainability
        z_abs = {k: abs(v) for k, v in base_eval["z_scores"].items()}
        total_z = sum(z_abs.values()) or 1.0
        contributions = {
            k: round(v / total_z, 4)
            for k, v in sorted(z_abs.items(), key=lambda kv: kv[1], reverse=True)
        }

        reasons: list[str] = list(rule_reasons)
        for dev in base_eval["deviating_features"][:3]:
            reasons.append(
                f"{dev['feature']} at {dev['value']} deviates from baseline mean "
                f"{dev['baseline_mean']} (z={dev['z_score']:+.2f})"
            )

        # Combine Isolation Forest outlier score with baseline z-score to suppress harmless jitter
        ml_flagged = (pred == -1 or if_raw >= 0.60) and (base_eval["max_abs_z"] >= 3.2 or risk_score >= 0.72)
        z_flagged = base_eval["max_abs_z"] >= 4.0
        is_anomaly = bool(ml_flagged or z_flagged or rule_status in ("WARNING", "CRITICAL"))

        if ml_flagged and not reasons:
            reasons.append(
                f"Isolation Forest flagged multivariate anomaly (score={risk_score:.2f}, decision={raw_decision:.3f})"
            )
        elif not reasons:
            reasons.append("Within per-machine baseline and Isolation Forest normal boundary")

        return {
            "machine_id": machine_id,
            "detector_mode": "isolation_forest+baseline",
            "baseline_ready": True,
            "sample_count": len(history),
            "min_samples": self.min_samples,
            "is_anomaly": is_anomaly,
            "anomaly_score": risk_score,
            "raw_decision_score": round(raw_decision, 4),
            "z_scores": base_eval["z_scores"],
            "max_abs_z": base_eval["max_abs_z"],
            "feature_contributions": contributions,
            "reasons": reasons,
            "baseline": baseline,
        }
