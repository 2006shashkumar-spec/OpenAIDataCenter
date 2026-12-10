"""Monitoring Agent: collects authoritative machine state, health, and active alerts."""
from __future__ import annotations

from typing import Any

from ..database.store import new_id, utcnow
from ..tools.ops_tools import get_machine_snapshot


def run_monitoring_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    store = ctx["store"]
    settings = ctx["settings"]
    machine_id = state["machine_id"]

    snap = get_machine_snapshot(store, settings, machine_id)
    if not snap["found"]:
        trace = list(state.get("reasoning_trace", []))
        trace.append(
            {
                "agent": "monitoring",
                "status": "error",
                "summary": f"Machine '{machine_id}' not found in registry.",
                "evidence": [],
                "cited_evidence_ids": [],
            }
        )
        return {
            "error": f"Unknown machine {machine_id}",
            "monitoring_report": {"found": False},
            "reasoning_trace": trace,
        }

    machine = snap["machine"]
    health = snap["health"]
    latest = snap["latest"] or {}
    open_alerts = snap["open_alerts"]

    mon_ev_id = new_id("ev-mon")
    store.register_evidence(
        mon_ev_id,
        {
            "kind": "monitoring_snapshot",
            "machine_id": machine_id,
            "health_status": health["status"],
            "timestamp": utcnow(),
        },
    )
    cited_ids = [mon_ev_id, machine_id]
    if latest.get("evidence_id"):
        cited_ids.append(latest["evidence_id"])
    for al in open_alerts[:5]:
        cited_ids.append(al["alert_id"])

    evidence = [
        f"data_source={machine['data_source']}, platform={machine['platform']}",
        f"health_status={health['status']} (score={health['score']})",
        f"temperature={health['temperature']}",
        f"open_alerts={len(open_alerts)}, history_samples={len(snap['history'])}",
    ]
    if snap["host_machine_id"]:
        evidence.append(f"shares_resources_with={snap['host_machine_id']}")
    if snap["guest_machines"]:
        evidence.append(f"hosts_virtual_guests={len(snap['guest_machines'])}")

    report = {
        "found": True,
        "machine_id": machine_id,
        "hostname": machine["hostname"],
        "data_source": machine["data_source"],
        "platform": machine["platform"],
        "health": health,
        "latest_metric": latest,
        "open_alerts": open_alerts,
        "host_machine_id": snap["host_machine_id"],
        "guest_machines": snap["guest_machines"],
        "history": snap["history"],
        "evidence_id": mon_ev_id,
        "cited_evidence_ids": list(dict.fromkeys(cited_ids)),
    }
    trace = list(state.get("reasoning_trace", []))
    trace.append(
        {
            "agent": "monitoring",
            "status": "completed",
            "summary": (
                f"Collected snapshot for {machine['hostname']} ({machine['data_source']}): "
                f"status={health['status']}, open_alerts={len(open_alerts)}."
            ),
            "evidence": evidence,
            "cited_evidence_ids": report["cited_evidence_ids"],
        }
    )
    return {"monitoring_report": report, "reasoning_trace": trace}
