"""Correlation Agent: discovers cross-machine contention and shared-host effects."""
from __future__ import annotations

from typing import Any

from ..tools.ops_tools import compute_cross_machine_correlations


def run_correlation_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    mon = state.get("monitoring_report", {})
    trace = list(state.get("reasoning_trace", []))
    if not mon.get("found"):
        return {"correlation_report": {"skipped": True}, "reasoning_trace": trace}

    corr = compute_cross_machine_correlations(ctx["store"], mon["machine_id"])
    peers = corr["correlated_machines"]
    evidence = list(corr["notes"])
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
        }
    )
    return {"correlation_report": corr, "reasoning_trace": trace}
