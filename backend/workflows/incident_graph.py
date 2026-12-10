"""LangGraph multi-agent incident orchestration workflow.

Seven specialized nodes:
1. monitoring  -> machine snapshot, health, active alerts, host/VM link
2. anomaly     -> per-machine baseline + Isolation Forest deviation
3. correlation -> cross-machine correlations & host-guest contention attribution
4. root_cause  -> ranked causal hypotheses citing stored evidence IDs
5. falsifier   -> information-gain diagnostic check + top-cause falsification
6. remediation -> reversible action proposal gated by the Safety Engine
7. commander   -> incident severity, verdict, and explainable reasoning trace
"""
from __future__ import annotations

from typing import Any, Optional, TypedDict

from ..agents.anomaly_agent import run_anomaly_agent
from ..agents.commander_agent import run_commander_agent
from ..agents.correlation_agent import run_correlation_agent
from ..agents.falsifier_agent import run_falsifier_agent
from ..agents.monitoring_agent import run_monitoring_agent
from ..agents.remediation_agent import run_remediation_agent
from ..agents.root_cause_agent import run_root_cause_agent
from ..database.store import new_id, utcnow
from ..services.evidence_verifier import verify_incident_grounding


class IncidentState(TypedDict, total=False):
    machine_id: str
    trigger_alert_id: Optional[str]
    human_approved: bool
    error: Optional[str]
    monitoring_report: dict[str, Any]
    anomaly_report: dict[str, Any]
    correlation_report: dict[str, Any]
    root_cause_report: dict[str, Any]
    falsification_report: dict[str, Any]
    remediation_plan: dict[str, Any]
    commander_summary: dict[str, Any]
    reasoning_trace: list[dict[str, Any]]


def _route_after_monitoring(state: IncidentState) -> str:
    if state.get("error") or not state.get("monitoring_report", {}).get("found"):
        return "commander"
    return "anomaly"


def _build_langgraph_app(ctx: dict[str, Any]):
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(IncidentState)
    graph.add_node("monitoring", lambda s: run_monitoring_agent(s, ctx))
    graph.add_node("anomaly", lambda s: run_anomaly_agent(s, ctx))
    graph.add_node("correlation", lambda s: run_correlation_agent(s, ctx))
    graph.add_node("root_cause", lambda s: run_root_cause_agent(s, ctx))
    graph.add_node("falsifier", lambda s: run_falsifier_agent(s, ctx))
    graph.add_node("remediation", lambda s: run_remediation_agent(s, ctx))
    graph.add_node("commander", lambda s: run_commander_agent(s, ctx))

    graph.add_edge(START, "monitoring")
    graph.add_conditional_edges(
        "monitoring",
        _route_after_monitoring,
        {"anomaly": "anomaly", "commander": "commander"},
    )
    graph.add_edge("anomaly", "correlation")
    graph.add_edge("correlation", "root_cause")
    graph.add_edge("root_cause", "falsifier")
    graph.add_edge("falsifier", "remediation")
    graph.add_edge("remediation", "commander")
    graph.add_edge("commander", END)
    return graph.compile()


def _run_sequential_fallback(initial_state: IncidentState, ctx: dict[str, Any]) -> IncidentState:
    state: dict[str, Any] = dict(initial_state)
    state.update(run_monitoring_agent(state, ctx))
    if _route_after_monitoring(state) == "anomaly":
        for fn in (
            run_anomaly_agent,
            run_correlation_agent,
            run_root_cause_agent,
            run_falsifier_agent,
            run_remediation_agent,
        ):
            state.update(fn(state, ctx))
    state.update(run_commander_agent(state, ctx))
    return state  # type: ignore[return-value]


def run_incident_investigation(
    store: Any,
    settings: Any,
    detector: Any,
    safety: Any,
    machine_id: str,
    trigger_alert_id: Optional[str] = None,
    human_approved: bool = False,
) -> dict[str, Any]:
    """Execute the 7-agent investigation workflow, verify evidence grounding, and persist."""
    ctx = {"store": store, "settings": settings, "detector": detector, "safety": safety}
    initial: IncidentState = {
        "machine_id": machine_id,
        "trigger_alert_id": trigger_alert_id,
        "human_approved": human_approved,
        "reasoning_trace": [],
    }

    try:
        app = _build_langgraph_app(ctx)
        final_state = app.invoke(initial)
        orchestrator = "langgraph"
    except ImportError:
        final_state = _run_sequential_fallback(initial, ctx)
        orchestrator = "state_machine_fallback"

    mon = final_state.get("monitoring_report", {})
    cmd = final_state.get("commander_summary", {})
    rc = final_state.get("root_cause_report", {})
    fals = final_state.get("falsification_report", {})
    rem = final_state.get("remediation_plan", {})
    anom = final_state.get("anomaly_report", {})
    corr = final_state.get("correlation_report", {})

    now = utcnow()
    incident = {
        "incident_id": new_id("inc"),
        "machine_id": machine_id,
        "hostname": mon.get("hostname", "unknown"),
        "data_source": mon.get("data_source", "REAL"),
        "trigger_alert_id": trigger_alert_id,
        "orchestrator": orchestrator,
        "status": cmd.get("incident_status", "OPEN"),
        "severity": cmd.get("severity", "INFO"),
        "summary": cmd.get("executive_summary", ""),
        "primary_cause": rc.get("primary_cause", ""),
        "primary_category": rc.get("primary_category", ""),
        "confidence": rc.get("confidence", 0.0),
        "hypotheses": rc.get("hypotheses", []),
        "llm_narrative": rc.get("llm_narrative"),
        "falsification_report": fals,
        "anomaly_summary": anom,
        "correlation_summary": {
            "shared_host_contention": corr.get("shared_host_contention", False),
            "host_guest_contention": corr.get("host_guest_contention"),
            "correlated_machines": corr.get("correlated_machines", []),
            "notes": corr.get("notes", []),
        },
        "remediation_plan": rem,
        "reasoning_trace": final_state.get("reasoning_trace", []),
        "created_at": now,
        "updated_at": now,
    }
    incident["grounding_verification"] = verify_incident_grounding(store, incident)
    store.create_incident(incident)
    store.audit_log(
        "incident-commander",
        "incident_investigated",
        {
            "incident_id": incident["incident_id"],
            "machine_id": machine_id,
            "severity": incident["severity"],
            "orchestrator": orchestrator,
            "grounded": incident["grounding_verification"]["grounded"],
        },
    )
    return incident
