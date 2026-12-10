"""Remediation Agent: proposes reversible actions gated by the Safety Engine."""
from __future__ import annotations

from typing import Any

from ..security.safety import ACTION_CATALOG

_CATEGORY_TO_ACTION = {
    "cpu_saturation": "throttle_batch_job",
    "memory_pressure": "restart_noncritical_service",
    "disk_pressure": "rotate_logs",
    "network_congestion": "throttle_batch_job",
    "multivariate_anomaly": "clear_temp_cache",
    "availability": "inspect_only",
    "healthy": "inspect_only",
}


def run_remediation_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    mon = state.get("monitoring_report", {})
    rc = state.get("root_cause_report", {})
    fals = state.get("falsification_report", {})
    trace = list(state.get("reasoning_trace", []))
    if not mon.get("found"):
        return {"remediation_plan": {"actions": []}, "reasoning_trace": trace}

    category = rc.get("primary_category", "healthy")
    # If the Falsifier agent disproved the top hypothesis, fall back to safe read-only inspection
    action_id = "inspect_only" if fals.get("falsified") else _CATEGORY_TO_ACTION.get(category, "inspect_only")
    meta = ACTION_CATALOG[action_id]
    machine = {
        "machine_id": mon["machine_id"],
        "hostname": mon["hostname"],
        "data_source": mon["data_source"],
    }
    decision = ctx["safety"].evaluate(
        ctx["settings"],
        ctx["store"],
        machine,
        action_id,
        human_approved=bool(state.get("human_approved", False)),
    )

    cited = list(
        dict.fromkeys(list(rc.get("cited_evidence_ids", [])) + list(fals.get("cited_evidence_ids", [])))
    )
    plan = {
        "recommended_action": action_id,
        "description": meta["description"],
        "risk": meta["risk"],
        "reversible": meta["reversible"],
        "rollback": meta["rollback"],
        "safety_decision": decision.to_dict(),
        "executed": False,
        "cited_evidence_ids": cited,
    }
    trace.append(
        {
            "agent": "remediation",
            "status": "completed",
            "summary": (
                f"Proposed '{action_id}' (risk={meta['risk']}); "
                f"Safety Engine -> {decision.execution_mode}."
            ),
            "evidence": [decision.reason, f"blast_radius_pct={decision.blast_radius_pct}%"],
            "cited_evidence_ids": cited,
        }
    )
    return {"remediation_plan": plan, "reasoning_trace": trace}
