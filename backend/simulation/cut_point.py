"""Failure-Chain Cut Point Solver (Addendum C.6).

Computes the lowest-risk intervention that breaks a cascading failure chain in
the simulated data-center dependency graph and explains why.
"""
from __future__ import annotations

from typing import Any

from ..security.safety import ACTION_CATALOG

_FAULT_ACTION = {
    "cpu_saturation": "throttle_batch_job",
    "memory_leak": "restart_noncritical_service",
    "disk_pressure": "rotate_logs",
    "network_congestion": "throttle_batch_job",
    "cascading_db_slowdown": "restart_noncritical_service",
}
_RISK_WEIGHT = {"NONE": 0.5, "LOW": 1.0, "MEDIUM": 1.5, "HIGH": 3.0}


def compute_failure_chain_cut_point(
    topology: list[dict[str, Any]],
    active_faults: dict[str, Any],
) -> dict[str, Any]:
    """Find the lowest-risk intervention node/action that breaks active cascades."""
    if not active_faults:
        return {
            "has_active_cascade": False,
            "recommended_node": None,
            "recommended_action": "inspect_only",
            "risk": "NONE",
            "nodes_protected": [],
            "cascade_edges_broken": [],
            "why": "No active faults in simulator; no cut-point intervention required.",
            "candidates": [],
        }

    # Reverse adjacency: provider -> list of dependents
    dependents_map: dict[str, list[str]] = {n["machine_id"]: [] for n in topology}
    for node in topology:
        for dep in node.get("depends_on", []):
            dependents_map.setdefault(dep, []).append(node["machine_id"])

    def _reachable_dependents(start: str) -> list[str]:
        visited: list[str] = []
        stack = [start]
        seen = {start}
        while stack:
            cur = stack.pop()
            for nxt in dependents_map.get(cur, []):
                if nxt not in seen:
                    seen.add(nxt)
                    visited.append(nxt)
                    stack.append(nxt)
        return visited

    candidates: list[dict[str, Any]] = []
    for node in topology:
        mid = node["machine_id"]
        fault = active_faults.get(mid)
        if fault is None:
            # Check if node sits on an active downstream path
            affected_upstream = any(dep in active_faults for dep in node.get("depends_on", []))
            if not affected_upstream:
                continue
            action_id = "scale_worker_pool"
        else:
            action_id = _FAULT_ACTION.get(fault.fault_type, "throttle_batch_job")

        risk = ACTION_CATALOG[action_id]["risk"]
        downstream = _reachable_dependents(mid)
        protected = [mid] + downstream
        edges_broken = [(mid, d) for d in dependents_map.get(mid, [])]
        # Score maximizes protected nodes per unit of intervention risk
        efficiency = round(len(protected) / _RISK_WEIGHT.get(risk, 2.0), 3)
        is_root_fault = fault is not None
        candidates.append(
            {
                "node_id": mid,
                "role": node.get("role"),
                "is_root_fault": is_root_fault,
                "action_id": action_id,
                "risk": risk,
                "nodes_protected": protected,
                "protected_count": len(protected),
                "cascade_edges_broken": [f"{a} -> {b}" for a, b in edges_broken],
                "efficiency_score": efficiency,
            }
        )

    candidates.sort(
        key=lambda c: (c["is_root_fault"], c["efficiency_score"], c["protected_count"]),
        reverse=True,
    )
    best = candidates[0]
    why = (
        f"Intervening at '{best['node_id']}' ({best['role']}) with '{best['action_id']}' (risk={best['risk']}) "
        f"targets the upstream root fault and cuts {len(best['cascade_edges_broken'])} cascade edge(s), "
        f"protecting {best['protected_count']} node(s): {', '.join(best['nodes_protected'])}."
    )
    return {
        "has_active_cascade": len(best["nodes_protected"]) > 1,
        "recommended_node": best["node_id"],
        "recommended_action": best["action_id"],
        "risk": best["risk"],
        "nodes_protected": best["nodes_protected"],
        "cascade_edges_broken": best["cascade_edges_broken"],
        "why": why,
        "candidates": candidates,
    }
