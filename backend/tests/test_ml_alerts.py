from datetime import timedelta
from backend.database.store import MemoryStore, utcnow
from backend.ml.anomaly import PerMachineAnomalyDetector
from backend.ml.baseline import compute_machine_baseline
from backend.services.alerts import AlertService
from backend.services.ingestion import process_metric_sample


def _sample(cpu=20.0, ram=40.0, disk=50.0, net_s=10000.0, net_r=20000.0, ts=None):
    return {
        "timestamp": ts or utcnow(),
        "cpu_percent": cpu,
        "ram_percent": ram,
        "disk_percent": disk,
        "net_bytes_sent": 1000,
        "net_bytes_recv": 2000,
        "net_sent_per_sec": net_s,
        "net_recv_per_sec": net_r,
        "temperature_c": None,
    }


def test_baseline_and_isolation_forest_anomaly():
    t0 = utcnow()
    history = [_sample(cpu=20.0 + (i % 4), ram=40.0 + (i % 2), ts=t0 - timedelta(seconds=5 * (25 - i))) for i in range(25)]
    base = compute_machine_baseline(history, min_samples=20)
    assert base["baseline_ready"] is True
    assert 19.0 <= base["features"]["cpu_percent"]["mean"] <= 24.0

    det = PerMachineAnomalyDetector(min_samples=20)
    normal_res = det.evaluate("m1", _sample(cpu=21.0, ram=41.0, ts=t0), history)
    assert normal_res["detector_mode"] == "isolation_forest+baseline"
    assert normal_res["is_anomaly"] is False

    spike_res = det.evaluate("m1", _sample(cpu=96.0, ram=91.0, net_s=400000.0, ts=t0), history)
    assert spike_res["is_anomaly"] is True
    assert spike_res["anomaly_score"] >= 0.55
    assert spike_res["max_abs_z"] > 3.0


def test_alert_deduplication_and_auto_resolution():
    store = MemoryStore()
    machine = {"machine_id": "m-1", "hostname": "win-host", "data_source": "REAL"}
    store.create_machine({**machine, "os_name": "Windows 11", "platform": "windows", "token_hash": "x", "last_seen": None})
    det = PerMachineAnomalyDetector(min_samples=20)
    alerts = AlertService(resolve_after_clean=2)

    # Repeated high CPU opens 1 deduplicated alert with occurrence_count=3
    for _ in range(3):
        process_metric_sample(store, det, alerts, machine, _sample(cpu=97.0))
    open_alerts = store.list_alerts(status="OPEN", machine_id="m-1")
    cpu_alerts = [a for a in open_alerts if a["dedup_key"] == "threshold:cpu_percent"]
    assert len(cpu_alerts) == 1
    assert cpu_alerts[0]["occurrence_count"] == 3
    assert cpu_alerts[0]["severity"] == "CRITICAL"

    # Two consecutive clean samples auto-resolve the alert
    process_metric_sample(store, det, alerts, machine, _sample(cpu=18.0))
    process_metric_sample(store, det, alerts, machine, _sample(cpu=19.0))
    assert store.list_alerts(status="OPEN", machine_id="m-1") == []
    resolved = store.list_alerts(status="RESOLVED", machine_id="m-1")
    assert len(resolved) >= 1
