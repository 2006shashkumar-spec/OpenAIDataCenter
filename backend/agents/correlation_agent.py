"""Correlation Agent: discovers cross-machine contention and host-guest noisy neighbours."""
from __future__ import annotations

from typing import Any

from ..database.store import new_id, utcnow
from ..services.contention import analyze_host_guest_contention
from ..tools.ops_tools import compute_cross_machine_correlations


def run_correlation_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    mon = state.get("monitoring_report", {})
    trace = list(state.get("reasoning_trace", []))
    store = ctx["store"]
    if not mon.get("found"):
        return {"correlation_report": {"skipped": True}, "reasoning_trace": trace}

    corr = compute_cross_machine_correlations(store, mon["machine_id"])
    contention = analyze_host_guest_contention(store, mon["machine_id"])
    ev_id = new_id("ev-cor")
    store.register_evidence(
        ev_id,
        {
            "kind": "correlation_eval",
            "machine_id": mon["machine_id"],
            "shared_host_contention": corr["shared_host_contention"] or contention.get("contention_detected", False),
            "timestamp": utcnow(),
        },
    )

    if contention.get("contention_detected"):
        corr["shared_host_contention"] = True
    corr["host_guest_contention"] = contention

    cited = [ev_id] + list(contention.get("cited_evidence_ids", []))
    for p in corr["correlated_machines"][:5]:
        cited.append(p["machine_id"])
    cited_unique = list(dict.fromkeys(cited))
    corr["cited_evidence_ids"] = cited_unique

    peers = corr["correlated_machines"]
    evidence = list(corr["notes"])
    if contention.get("has_host_guest_link"):
        evidence.append(contention["disclosure"])
    for p in peers[:3]:
        evidence.append(
            f"peer={p['hostname']} ({p['relationship']}, cpu_r={p['cpu_correlation']}, alerts={p['active_alert_count']})"
        )

    trace.append(
        {
            "agent": "correlation",
            "status": "completed",
            "summary": (
                f"Evaluated fleet correlations: {len(peers)} correlated peer(s), "
                f"shared_host_contention={corr['shared_host_contention']}."
            ),
            "evidence": evidence,
            "cited_evidence_ids": cited_unique,
        }
    )
    return {"correlation_report": corr, "reasoning_trace": trace}
