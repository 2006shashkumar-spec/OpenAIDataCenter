"""Unified metric ingestion -> baseline -> Isolation Forest -> alert pipeline.

Used identically by real agents (POST /api/v1/metrics) and the Data-Center
Simulator so REAL and SIMULATED telemetry share one audited processing path
while strictly preserving `data_source`.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from ..database.store import new_id, utcnow


def process_metric_sample(
    store: Any,
    detector: Any,
    alert_service: Any,
    machine: dict[str, Any],
    sample_data: dict[str, Any],
    live_hub: Any = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    now = now or utcnow()
    mid = machine["machine_id"]

    metric_ev_id = new_id("ev-met")
    doc = dict(sample_data)
    doc["evidence_id"] = metric_ev_id
    doc["agent_reported_timestamp"] = sample_data.get("timestamp")
    doc["timestamp"] = now  # server time is authoritative
    doc["machine_id"] = mid
    doc["data_source"] = machine["data_source"]

    store.insert_metric(doc)
    store.register_evidence(
        metric_ev_id,
        {
            "kind": "metric_sample",
            "machine_id": mid,
            "data_source": machine["data_source"],
            "timestamp": now,
            "cpu_percent": doc.get("cpu_percent"),
            "ram_percent": doc.get("ram_percent"),
            "disk_percent": doc.get("disk_percent"),
        },
    )
    store.touch_machine(mid, now)

    history = store.recent_metrics(mid, limit=200)
    anomaly_result = detector.evaluate(mid, doc, history)
    store.upsert_baseline(mid, anomaly_result["baseline"])

    anom_ev_id = new_id("ev-ano")
    anomaly_record = {
        "evidence_id": anom_ev_id,
        "machine_id": mid,
        "hostname": machine["hostname"],
        "data_source": machine["data_source"],
        "timestamp": now,
        "detector_mode": anomaly_result["detector_mode"],
        "baseline_ready": anomaly_result["baseline_ready"],
        "is_anomaly": anomaly_result["is_anomaly"],
        "anomaly_score": anomaly_result["anomaly_score"],
        "raw_decision_score": anomaly_result["raw_decision_score"],
        "max_abs_z": anomaly_result["max_abs_z"],
        "feature_contributions": anomaly_result["feature_contributions"],
        "reasons": anomaly_result["reasons"],
    }
    store.insert_anomaly(anomaly_record)
    store.register_evidence(
        anom_ev_id,
        {
            "kind": "anomaly_evaluation",
            "machine_id": mid,
            "data_source": machine["data_source"],
            "timestamp": now,
            "is_anomaly": anomaly_result["is_anomaly"],
            "anomaly_score": anomaly_result["anomaly_score"],
            "max_abs_z": anomaly_result["max_abs_z"],
        },
    )

    alert_events = alert_service.evaluate_sample(store, machine, doc, anomaly_result, now=now)

    if live_hub is not None:
        live_hub.broadcast_sync(
            "metric",
            {
                "machine_id": mid,
                "hostname": machine["hostname"],
                "data_source": machine["data_source"],
                "timestamp": now,
                "cpu_percent": doc["cpu_percent"],
                "ram_percent": doc["ram_percent"],
                "disk_percent": doc["disk_percent"],
                "is_anomaly": anomaly_result["is_anomaly"],
                "anomaly_score": anomaly_result["anomaly_score"],
            },
        )
        for al in alert_events["active"]:
            live_hub.broadcast_sync("alert", al)

    return {"anomaly": anomaly_record, "alerts": alert_events}
