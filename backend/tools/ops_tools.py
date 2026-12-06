"""Typed inspection and analysis tools used by the six LangGraph agents."""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional
import numpy as np

from ..database.store import utcnow
from ..services.health import evaluate_health


def get_machine_snapshot(store: Any, settings: Any, machine_id: str) -> dict[str, Any]:
    """Return machine metadata, health evaluation, latest metric, and recent window."""
    machine = store.get_machine(machine_id)
    if not machine:
        return {"found": False, "machine_id": machine_id}
    latest = store.latest_metric(machine_id)
    status, score, reasons = evaluate_health(
        latest, machine.get("last_seen"), settings.agent_stale_seconds
    )
    history = store.recent_metrics(machine_id, limit=60)
    alerts = store.list_alerts(machine_id=machine_id, limit=25)
    open_alerts = [a for a in alerts if a["status"] in ("OPEN", "ACKNOWLEDGED")]
    host_id = machine.get("host_machine_id")
    guests = [
        {"machine_id": m["machine_id"], "hostname": m["hostname"]}
        for m in store.list_machines()
        if m.get("host_machine_id") == machine_id
    ]
    return {
        "found": True,
        "machine": machine,
        "health": {
            "status": status,
            "score": score,
            "reasons": reasons,
            "temperature": (
                f"{latest['temperature_c']:.1f} C"
                if latest and latest.get("temperature_c") is not None
                else "Sensor unavailable"
            ),
        },
        "latest": latest,
        "history": history,
        "open_alerts": open_alerts,
        "host_machine_id": host_id,
        "guest_machines": guests,
    }


def compute_cross_machine_correlations(
    store: Any,
    target_machine_id: str,
    window_minutes: int = 15,
) -> dict[str, Any]:
    """Compute time-bucketed metric correlations & co-occurring alerts across machines."""
    target = store.get_machine(target_machine_id)
    if not target:
        return {"correlated_machines": [], "shared_host_contention": False, "notes": []}

    since = utcnow() - timedelta(minutes=window_minutes)
    target_rows = store.metric_history(target_machine_id, since, limit=120)
    target_cpu = [float(r["cpu_percent"]) for r in target_rows if r.get("cpu_percent") is not None]
    target_ram = [float(r["ram_percent"]) for r in target_rows if r.get("ram_percent") is not None]

    correlated: list[dict[str, Any]] = []
    shared_host_contention = False
    notes: list[str] = []

    target_host = target.get("host_machine_id")
    for other in store.list_machines():
        oid = other["machine_id"]
        if oid == target_machine_id:
            continue
        # Never conflate REAL and SIMULATED correlations silently; mark data_source explicitly
        other_rows = store.metric_history(oid, since, limit=120)
        other_alerts = [
            a for a in store.list_alerts(machine_id=oid, limit=10)
            if a["status"] in ("OPEN", "ACKNOWLEDGED")
        ]
        is_host_pair = (
            (target_host is not None and oid == target_host)
            or (other.get("host_machine_id") == target_machine_id)
            or (target_host is not None and other.get("host_machine_id") == target_host)
        )

        cpu_corr: Optional[float] = None
        ram_corr: Optional[float] = None
        n_common = min(len(target_cpu), len(other_rows))
        if n_common >= 5:
            t_c = np.asarray(target_cpu[-n_common:], dtype=float)
            o_c = np.asarray([float(r["cpu_percent"]) for r in other_rows[-n_common:]], dtype=float)
            if np.std(t_c) > 0.5 and np.std(o_c) > 0.5:
                cpu_corr = round(float(np.corrcoef(t_c, o_c)[0, 1]), 3)
            t_r = np.asarray(target_ram[-n_common:], dtype=float)
            o_r = np.asarray([float(r["ram_percent"]) for r in other_rows[-n_common:]], dtype=float)
            if np.std(t_r) > 0.5 and np.std(o_r) > 0.5:
                ram_corr = round(float(np.corrcoef(t_r, o_r)[0, 1]), 3)

        if is_host_pair and (other_alerts or (cpu_corr is not None and cpu_corr >= 0.65)):
            shared_host_contention = True
            notes.append(
                f"{other['hostname']} ({oid}) shares physical host hardware with {target['hostname']}"
            )

        if other_alerts or (cpu_corr is not None and abs(cpu_corr) >= 0.65) or is_host_pair:
            correlated.append(
                {
                    "machine_id": oid,
                    "hostname": other["hostname"],
                    "data_source": other["data_source"],
                    "relationship": "shared_physical_host" if is_host_pair else "peer_fleet",
                    "cpu_correlation": cpu_corr,
                    "ram_correlation": ram_corr,
                    "active_alert_count": len(other_alerts),
                    "active_alert_titles": [a["title"] for a in other_alerts[:3]],
                }
            )

    if not notes and not correlated:
        notes.append("No significant cross-machine correlation detected in recent window.")

    return {
        "correlated_machines": correlated,
        "shared_host_contention": shared_host_contention,
        "notes": notes,
    }
