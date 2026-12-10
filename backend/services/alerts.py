"""Alert generation, deduplication, and auto-resolution service.

Combines transparent rule thresholds with Phase 3 per-machine baseline +
Isolation Forest anomaly output. Every alert preserves `data_source` (REAL vs SIMULATED).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from ..database.store import new_id, utcnow
from .health import THRESHOLDS, LABELS

_SEVERITY_RANK = {"INFO": 1, "WARNING": 2, "CRITICAL": 3}


class AlertService:
    """Stateful alert evaluator with deduplication and hysteresis auto-resolve."""

    def __init__(self, resolve_after_clean: int = 2) -> None:
        self.resolve_after_clean = resolve_after_clean

    def _upsert_alert(
        self,
        store: Any,
        machine: dict[str, Any],
        dedup_key: str,
        severity: str,
        source: str,
        title: str,
        description: str,
        reasons: list[str],
        snapshot: dict[str, Any],
        now: datetime,
    ) -> dict[str, Any]:
        mid = machine["machine_id"]
        existing = store.find_active_alert(mid, dedup_key)
        if existing:
            new_sev = (
                severity
                if _SEVERITY_RANK[severity] > _SEVERITY_RANK[existing["severity"]]
                else existing["severity"]
            )
            patch = {
                "severity": new_sev,
                "title": title,
                "description": description,
                "reasons": reasons,
                "metric_snapshot": snapshot,
                "updated_at": now,
                "occurrence_count": int(existing.get("occurrence_count", 1)) + 1,
                "clean_streak": 0,
            }
            return store.update_alert(existing["alert_id"], patch)

        alert_id = new_id("al")
        ev_id = f"ev-{alert_id}"
        doc = {
            "alert_id": alert_id,
            "evidence_id": ev_id,
            "machine_id": mid,
            "hostname": machine["hostname"],
            "data_source": machine["data_source"],
            "dedup_key": dedup_key,
            "severity": severity,
            "source": source,
            "title": title,
            "description": description,
            "reasons": reasons,
            "metric_snapshot": snapshot,
            "status": "OPEN",
            "occurrence_count": 1,
            "clean_streak": 0,
            "created_at": now,
            "updated_at": now,
            "acknowledged_at": None,
            "resolved_at": None,
        }
        store.create_alert(doc)
        store.register_evidence(
            ev_id,
            {
                "kind": "alert",
                "alert_id": alert_id,
                "machine_id": mid,
                "severity": severity,
                "title": title,
                "timestamp": now,
            },
        )
        store.audit_log(
            "alert-engine",
            "alert_opened",
            {"alert_id": doc["alert_id"], "machine_id": mid, "severity": severity, "dedup_key": dedup_key},
        )
        return doc

    def _maybe_auto_resolve(
        self,
        store: Any,
        machine_id: str,
        active_keys: set[str],
        now: datetime,
    ) -> list[dict[str, Any]]:
        resolved: list[dict[str, Any]] = []
        open_alerts = store.list_alerts(status="OPEN", machine_id=machine_id, limit=50)
        for alert in open_alerts:
            if alert["dedup_key"] in active_keys or alert["dedup_key"] == "offline":
                continue
            streak = int(alert.get("clean_streak", 0)) + 1
            if streak >= self.resolve_after_clean:
                updated = store.update_alert(
                    alert["alert_id"],
                    {
                        "status": "RESOLVED",
                        "clean_streak": streak,
                        "resolved_at": now,
                        "updated_at": now,
                    },
                )
                store.audit_log(
                    "alert-engine",
                    "alert_auto_resolved",
                    {"alert_id": alert["alert_id"], "machine_id": machine_id, "dedup_key": alert["dedup_key"]},
                )
                if updated:
                    resolved.append(updated)
            else:
                store.update_alert(alert["alert_id"], {"clean_streak": streak, "updated_at": now})
        return resolved

    def evaluate_sample(
        self,
        store: Any,
        machine: dict[str, Any],
        sample: dict[str, Any],
        anomaly_result: dict[str, Any],
        now: Optional[datetime] = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Inspect thresholds + ML anomaly output and open/update/resolve alerts."""
        now = now or utcnow()
        mid = machine["machine_id"]
        snapshot = {
            "cpu_percent": sample.get("cpu_percent"),
            "ram_percent": sample.get("ram_percent"),
            "disk_percent": sample.get("disk_percent"),
            "net_sent_per_sec": sample.get("net_sent_per_sec"),
            "net_recv_per_sec": sample.get("net_recv_per_sec"),
            "anomaly_score": anomaly_result.get("anomaly_score"),
            "max_abs_z": anomaly_result.get("max_abs_z"),
        }

        triggered_keys: set[str] = set()
        opened_or_updated: list[dict[str, Any]] = []

        # 1. Transparent rule-based resource alerts
        for key, (warn, crit) in THRESHOLDS.items():
            val = sample.get(key)
            if val is None:
                continue
            label = LABELS[key]
            dedup = f"threshold:{key}"
            if val >= crit:
                triggered_keys.add(dedup)
                opened_or_updated.append(
                    self._upsert_alert(
                        store,
                        machine,
                        dedup,
                        "CRITICAL",
                        "threshold",
                        f"Critical {label} usage on {machine['hostname']} ({val:.1f}%)",
                        f"{label} reached {val:.1f}%, exceeding critical threshold {crit}%.",
                        [f"{label} at {val:.1f}% (>= {crit}%)"],
                        snapshot,
                        now,
                    )
                )
            elif val >= warn:
                triggered_keys.add(dedup)
                opened_or_updated.append(
                    self._upsert_alert(
                        store,
                        machine,
                        dedup,
                        "WARNING",
                        "threshold",
                        f"Elevated {label} usage on {machine['hostname']} ({val:.1f}%)",
                        f"{label} reached {val:.1f}%, exceeding warning threshold {warn}%.",
                        [f"{label} at {val:.1f}% (>= {warn}%)"],
                        snapshot,
                        now,
                    )
                )

        # 2. Per-machine Isolation Forest + baseline anomaly alert
        if anomaly_result.get("baseline_ready") and anomaly_result.get("is_anomaly"):
            risk = float(anomaly_result.get("anomaly_score") or 0.0)
            max_z = float(anomaly_result.get("max_abs_z") or 0.0)
            if risk >= 0.6 or max_z >= 3.5:
                dedup = "ml:isolation_forest"
                triggered_keys.add(dedup)
                sev = "CRITICAL" if (risk >= 0.8 or max_z >= 5.0) else "WARNING"
                source = "isolation_forest" if risk >= 0.6 else "baseline_zscore"
                opened_or_updated.append(
                    self._upsert_alert(
                        store,
                        machine,
                        dedup,
                        sev,
                        source,
                        f"ML anomaly detected on {machine['hostname']} (score {risk:.2f})",
                        f"Behavior deviated from {machine['hostname']}'s learned baseline (max |z|={max_z:.2f}).",
                        list(anomaly_result.get("reasons", [])),
                        snapshot,
                        now,
                    )
                )

        resolved = self._maybe_auto_resolve(store, mid, triggered_keys, now)
        return {"active": opened_or_updated, "resolved": resolved}

    def acknowledge(self, store: Any, alert_id: str, actor: str = "operator") -> Optional[dict[str, Any]]:
        alert = store.get_alert(alert_id)
        if not alert:
            return None
        now = utcnow()
        updated = store.update_alert(
            alert_id, {"status": "ACKNOWLEDGED", "acknowledged_at": now, "updated_at": now}
        )
        store.audit_log(actor, "alert_acknowledged", {"alert_id": alert_id})
        return updated

    def resolve(self, store: Any, alert_id: str, actor: str = "operator") -> Optional[dict[str, Any]]:
        alert = store.get_alert(alert_id)
        if not alert:
            return None
        now = utcnow()
        updated = store.update_alert(
            alert_id, {"status": "RESOLVED", "resolved_at": now, "updated_at": now}
        )
        store.audit_log(actor, "alert_resolved", {"alert_id": alert_id})
        return updated
