"""REST and WebSocket API routes for OpsGenie-Lite (Phases 1-8)."""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from ..database.store import new_machine_id, utcnow
from ..ml.baseline import compute_machine_baseline
from ..ml.evaluation import run_honest_evaluation
from ..ml.predictor import forecast_metrics
from ..schemas.models import (
    EgressAuditEntry,
    FaultInjectRequest,
    HealthReport,
    IncidentAnalyzeRequest,
    MachineRegister,
    MachineRegistered,
    MetricSample,
    RemediationApproveRequest,
    SimulatorRemediateRequest,
    SimulatorStartRequest,
    SimulatorStepRequest,
)
from ..security.auth import constant_time_equal, hash_token, new_agent_token
from ..security.safety import ACTION_CATALOG
from ..services.contention import analyze_host_guest_contention
from ..services.health import evaluate_health
from ..services.ingestion import process_metric_sample
from ..services.recovery_control import evaluate_recovery_attribution
from ..services.research import analyze_research_insights
from ..simulation.calibration import get_calibration_summary
from ..workflows.incident_graph import run_incident_investigation

router = APIRouter(prefix="/api/v1")
ws_router = APIRouter()


def _ctx(request: Request):
    st = request.app.state
    return st.store, st.settings, st.limiter


def require_dashboard(request: Request, x_api_key: str = Header(default="")):
    _, settings, _ = _ctx(request)
    if not constant_time_equal(x_api_key, settings.dashboard_api_key):
        raise HTTPException(401, "Invalid or missing X-API-Key")


def require_agent(request: Request, authorization: str = Header(default="")):
    store, _, limiter = _ctx(request)
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Missing agent bearer token")
    digest = hash_token(token)
    machine = next(
        (m for m in store.list_machines() if constant_time_equal(m["token_hash"], digest)),
        None,
    )
    if machine is None:
        raise HTTPException(401, "Invalid agent token")
    if not limiter.allow(machine["machine_id"]):
        raise HTTPException(429, "Rate limit exceeded")
    return machine


# ---- Status & Enrollment ----
@router.get("/status")
def status(request: Request):
    st = request.app.state
    open_alerts = len(st.store.list_alerts(status="OPEN", limit=500))
    open_incidents = len([i for i in st.store.list_incidents(limit=200) if i.get("status") == "OPEN"])
    return {
        "service": "OpsGenie-Lite",
        "storage": st.store.kind,
        "storage_ok": st.store.ping(),
        "operating_mode": st.settings.operating_mode,
        "real_remediation_enabled": st.settings.real_remediation_enabled,
        "open_alerts": open_alerts,
        "open_incidents": open_incidents,
        "simulator_running": st.simulator.running,
        "ws_clients": st.live_hub.client_count,
    }


@router.post("/machines/register", response_model=MachineRegistered)
def register(
    body: MachineRegister,
    request: Request,
    x_enrollment_key: str = Header(default=""),
):
    store, settings, _ = _ctx(request)
    if not constant_time_equal(x_enrollment_key, settings.agent_enrollment_key):
        raise HTTPException(401, "Invalid enrollment key")
    if body.host_machine_id and not store.get_machine(body.host_machine_id):
        raise HTTPException(422, "host_machine_id does not match a registered machine")
    token, mid = new_agent_token(), new_machine_id()
    store.create_machine(
        {
            "machine_id": mid,
            "hostname": body.hostname,
            "os_name": body.os_name,
            "platform": body.platform,
            "data_source": body.data_source,
            "host_machine_id": body.host_machine_id,
            "token_hash": hash_token(token),
            "registered_at": utcnow(),
            "last_seen": None,
        }
    )
    store.audit_log("agent-enrollment", "machine_registered", {"machine_id": mid, "hostname": body.hostname})
    return MachineRegistered(machine_id=mid, agent_token=token)


@router.post("/metrics", status_code=202)
def ingest(sample: MetricSample, request: Request, machine=Depends(require_agent)):
    st = request.app.state
    res = process_metric_sample(
        st.store,
        st.detector,
        st.alert_service,
        machine,
        sample.model_dump(),
        live_hub=st.live_hub,
    )
    return {
        "accepted": True,
        "is_anomaly": res["anomaly"]["is_anomaly"],
        "anomaly_score": res["anomaly"]["anomaly_score"],
    }


@router.post("/egress", status_code=202)
def report_egress(entry: EgressAuditEntry, request: Request, machine=Depends(require_agent)):
    store, _, _ = _ctx(request)
    doc = entry.model_dump()
    doc["machine_id"] = machine["machine_id"]
    doc["hostname"] = machine["hostname"]
    doc["timestamp"] = entry.timestamp or utcnow()
    store.insert_egress_audit(doc)
    return {"recorded": True}


@router.get("/egress", dependencies=[Depends(require_dashboard)])
def list_egress(request: Request, machine_id: Optional[str] = Query(default=None), limit: int = Query(100, ge=1, le=500)):
    store, _, _ = _ctx(request)
    rows = store.list_egress_audits(machine_id=machine_id, limit=limit)
    return {"count": len(rows), "egress_logs": rows}


# ---- Machine Health, History, Baselines, Anomalies, Forecasts, Research ----
def _health(store, settings, m) -> HealthReport:
    latest = store.latest_metric(m["machine_id"])
    last_seen = m.get("last_seen")
    st, score, reasons = evaluate_health(latest, last_seen, settings.agent_stale_seconds)
    temp = "Sensor unavailable"
    if latest and latest.get("temperature_c") is not None:
        temp = f"{latest['temperature_c']:.1f} C"
    return HealthReport(
        machine_id=m["machine_id"],
        hostname=m["hostname"],
        platform=m["platform"],
        data_source=m["data_source"],
        status=st,
        score=score,
        reasons=reasons,
        last_seen=last_seen,
        latest=latest,
        temperature=temp,
        shares_resources_with=m.get("host_machine_id"),
    )


@router.get("/machines", response_model=list[HealthReport], dependencies=[Depends(require_dashboard)])
def machines(request: Request, data_source: Optional[str] = Query(default=None)):
    store, settings, _ = _ctx(request)
    items = store.list_machines()
    if data_source in ("REAL", "SIMULATED"):
        items = [m for m in items if m.get("data_source") == data_source]
    return [_health(store, settings, m) for m in items]


@router.get("/machines/{machine_id}/health", response_model=HealthReport, dependencies=[Depends(require_dashboard)])
def machine_health(machine_id: str, request: Request):
    store, settings, _ = _ctx(request)
    m = store.get_machine(machine_id)
    if not m:
        raise HTTPException(404, "Unknown machine")
    return _health(store, settings, m)


@router.get("/machines/{machine_id}/metrics", dependencies=[Depends(require_dashboard)])
def history(
    machine_id: str,
    request: Request,
    minutes: int = Query(60, ge=1, le=10080),
    limit: int = Query(500, ge=1, le=5000),
):
    store, _, _ = _ctx(request)
    if not store.get_machine(machine_id):
        raise HTTPException(404, "Unknown machine")
    rows = store.metric_history(machine_id, utcnow() - timedelta(minutes=minutes), limit)
    return {"machine_id": machine_id, "count": len(rows), "metrics": rows}


@router.get("/machines/{machine_id}/baseline", dependencies=[Depends(require_dashboard)])
def machine_baseline(machine_id: str, request: Request):
    store, settings, _ = _ctx(request)
    if not store.get_machine(machine_id):
        raise HTTPException(404, "Unknown machine")
    cached = store.get_baseline(machine_id)
    if cached:
        return cached
    hist = store.recent_metrics(machine_id, limit=200)
    return {"machine_id": machine_id, **compute_machine_baseline(hist, settings.baseline_min_samples)}


@router.get("/machines/{machine_id}/anomalies", dependencies=[Depends(require_dashboard)])
def machine_anomalies(
    machine_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
):
    store, _, _ = _ctx(request)
    if not store.get_machine(machine_id):
        raise HTTPException(404, "Unknown machine")
    rows = store.list_anomalies(machine_id=machine_id, limit=limit)
    return {"machine_id": machine_id, "count": len(rows), "anomalies": rows}


@router.get("/machines/{machine_id}/forecast", dependencies=[Depends(require_dashboard)])
def machine_forecast(machine_id: str, request: Request):
    store, _, _ = _ctx(request)
    m = store.get_machine(machine_id)
    if not m:
        raise HTTPException(404, "Unknown machine")
    hist = store.recent_metrics(machine_id, limit=120)
    return {"machine_id": machine_id, "data_source": m["data_source"], **forecast_metrics(hist)}


@router.get("/machines/{machine_id}/research", dependencies=[Depends(require_dashboard)])
def machine_research(machine_id: str, request: Request):
    store, settings, _ = _ctx(request)
    m = store.get_machine(machine_id)
    if not m:
        raise HTTPException(404, "Unknown machine")
    hist = store.recent_metrics(machine_id, limit=200)
    return {
        "data_source": m["data_source"],
        **analyze_research_insights(machine_id, hist, settings.baseline_min_samples),
    }


@router.get("/machines/{machine_id}/contention", dependencies=[Depends(require_dashboard)])
def machine_contention(machine_id: str, request: Request):
    store, _, _ = _ctx(request)
    if not store.get_machine(machine_id):
        raise HTTPException(404, "Unknown machine")
    return analyze_host_guest_contention(store, machine_id)


# ---- Alerts ----
@router.get("/alerts", dependencies=[Depends(require_dashboard)])
def list_alerts(
    request: Request,
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    machine_id: Optional[str] = Query(default=None),
    data_source: Optional[str] = Query(default=None),
    limit: int = Query(200, ge=1, le=500),
):
    store, _, _ = _ctx(request)
    rows = store.list_alerts(
        status=status, severity=severity, machine_id=machine_id, data_source=data_source, limit=limit
    )
    return {"count": len(rows), "alerts": rows}


@router.post("/alerts/{alert_id}/acknowledge", dependencies=[Depends(require_dashboard)])
def ack_alert(alert_id: str, request: Request):
    st = request.app.state
    updated = st.alert_service.acknowledge(st.store, alert_id)
    if not updated:
        raise HTTPException(404, "Unknown alert")
    st.live_hub.broadcast_sync("alert", updated)
    return updated


@router.post("/alerts/{alert_id}/resolve", dependencies=[Depends(require_dashboard)])
def resolve_alert(alert_id: str, request: Request):
    st = request.app.state
    updated = st.alert_service.resolve(st.store, alert_id)
    if not updated:
        raise HTTPException(404, "Unknown alert")
    st.live_hub.broadcast_sync("alert", updated)
    return updated


# ---- Phase 4: LangGraph Multi-Agent Incident Investigation ----
@router.post("/incidents/analyze", dependencies=[Depends(require_dashboard)])
def analyze_incident(body: IncidentAnalyzeRequest, request: Request):
    st = request.app.state
    if not st.store.get_machine(body.machine_id):
        raise HTTPException(404, "Unknown machine")
    incident = run_incident_investigation(
        st.store,
        st.settings,
        st.detector,
        st.safety,
        machine_id=body.machine_id,
        trigger_alert_id=body.alert_id,
        human_approved=False,
    )
    st.live_hub.broadcast_sync("incident", incident)
    return incident


@router.get("/incidents", dependencies=[Depends(require_dashboard)])
def list_incidents(
    request: Request,
    machine_id: Optional[str] = Query(default=None),
    limit: int = Query(100, ge=1, le=500),
):
    store, _, _ = _ctx(request)
    rows = store.list_incidents(machine_id=machine_id, limit=limit)
    return {"count": len(rows), "incidents": rows}


@router.get("/incidents/{incident_id}", dependencies=[Depends(require_dashboard)])
def get_incident(incident_id: str, request: Request):
    store, _, _ = _ctx(request)
    inc = store.get_incident(incident_id)
    if not inc:
        raise HTTPException(404, "Unknown incident")
    return inc


@router.post("/incidents/{incident_id}/approve-remediation", dependencies=[Depends(require_dashboard)])
def approve_remediation(incident_id: str, body: RemediationApproveRequest, request: Request):
    st = request.app.state
    inc = st.store.get_incident(incident_id)
    if not inc:
        raise HTTPException(404, "Unknown incident")
    action_id = body.action_id or inc.get("remediation_plan", {}).get("recommended_action", "inspect_only")
    res = st.simulator.apply_remediation(
        inc["machine_id"],
        action_id,
        st.settings,
        st.store,
        st.safety,
        human_approved=True,
        actor=body.approved_by,
    )
    new_plan = dict(inc.get("remediation_plan", {}))
    new_plan["safety_decision"] = res["safety_decision"]
    new_plan["executed"] = res["executed"]
    new_plan["approved_by"] = body.approved_by
    updated = st.store.update_incident(
        incident_id,
        {
            "remediation_plan": new_plan,
            "status": "MITIGATED" if res["executed"] else inc["status"],
            "updated_at": utcnow(),
        },
    )
    st.live_hub.broadcast_sync("incident", updated)
    return {"incident": updated, "execution": res}


@router.post("/incidents/{incident_id}/verify-recovery", dependencies=[Depends(require_dashboard)])
def verify_incident_recovery(incident_id: str, request: Request, metric_key: str = Query(default="cpu_percent")):
    st = request.app.state
    inc = st.store.get_incident(incident_id)
    if not inc:
        raise HTTPException(404, "Unknown incident")
    inc_ts = inc["created_at"]
    history = st.store.recent_metrics(inc["machine_id"], limit=200)
    pre = [r for r in history if r["timestamp"] <= inc_ts]
    post = [r for r in history if r["timestamp"] > inc_ts]
    # If simulator is used and no post-incident ticks exist yet, advance 3 ticks when SIMULATED
    m = st.store.get_machine(inc["machine_id"])
    if not post and m and m.get("data_source") == "SIMULATED":
        st.simulator.step(st.store, st.detector, st.alert_service, live_hub=st.live_hub, steps=3)
        history = st.store.recent_metrics(inc["machine_id"], limit=200)
        post = [r for r in history if r["timestamp"] > inc_ts]
    attribution = evaluate_recovery_attribution(pre, post, metric_key=metric_key)
    updated = st.store.update_incident(incident_id, {"recovery_control": attribution, "updated_at": utcnow()})
    return {"incident": updated, "recovery_control": attribution}


# ---- Phase 5: Honest Evaluation on Labelled Synthetic Benchmark ----
@router.get("/ml/evaluation", dependencies=[Depends(require_dashboard)])
def ml_evaluation(request: Request, refresh: bool = Query(default=False)):
    st = request.app.state
    if refresh or st.cached_evaluation is None:
        st.cached_evaluation = run_honest_evaluation(seed=42)
    return st.cached_evaluation


# ---- Phase 7: Data-Center Simulator & Safety Engine ----
@router.get("/simulator/status", dependencies=[Depends(require_dashboard)])
def simulator_status(request: Request):
    st = request.app.state
    return {
        **st.simulator.status(),
        "operating_mode": st.settings.operating_mode,
        "real_remediation_enabled": st.settings.real_remediation_enabled,
        "action_catalog": ACTION_CATALOG,
    }


@router.post("/simulator/start", dependencies=[Depends(require_dashboard)])
async def simulator_start(body: SimulatorStartRequest, request: Request):
    st = request.app.state
    st.simulator.start(st, interval_seconds=body.interval_seconds)
    st.store.audit_log("operator", "simulator_started", {"interval_seconds": body.interval_seconds})
    return st.simulator.status()


@router.post("/simulator/stop", dependencies=[Depends(require_dashboard)])
def simulator_stop(request: Request):
    st = request.app.state
    st.simulator.stop()
    st.store.audit_log("operator", "simulator_stopped", {})
    return st.simulator.status()


@router.post("/simulator/step", dependencies=[Depends(require_dashboard)])
def simulator_step(body: SimulatorStepRequest, request: Request):
    st = request.app.state
    return st.simulator.step(
        st.store, st.detector, st.alert_service, live_hub=st.live_hub, steps=body.steps
    )


@router.post("/simulator/inject", dependencies=[Depends(require_dashboard)])
def simulator_inject(body: FaultInjectRequest, request: Request):
    st = request.app.state
    st.simulator.ensure_nodes_registered(st.store)
    try:
        res = st.simulator.inject_fault(body.machine_id, body.fault_type, body.intensity)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    st.store.audit_log("operator", "simulator_fault_injected", res)
    st.live_hub.broadcast_sync("simulator", st.simulator.status())
    return res


@router.post("/simulator/reset", dependencies=[Depends(require_dashboard)])
def simulator_reset(request: Request):
    st = request.app.state
    st.simulator.reset()
    st.store.audit_log("operator", "simulator_reset", {})
    st.live_hub.broadcast_sync("simulator", st.simulator.status())
    return st.simulator.status()


@router.post("/simulator/remediate", dependencies=[Depends(require_dashboard)])
def simulator_remediate(body: SimulatorRemediateRequest, request: Request):
    st = request.app.state
    try:
        return st.simulator.apply_remediation(
            body.machine_id,
            body.action_id,
            st.settings,
            st.store,
            st.safety,
            human_approved=body.human_approved,
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@router.get("/simulator/calibration", dependencies=[Depends(require_dashboard)])
def simulator_calibration(request: Request):
    st = request.app.state
    return {
        "summary": get_calibration_summary(st.store),
        "records": st.store.list_calibrations(limit=50),
    }


@router.get("/simulator/cut-point", dependencies=[Depends(require_dashboard)])
def simulator_cut_point(request: Request):
    st = request.app.state
    return st.simulator.cut_point()


@router.get("/settings", dependencies=[Depends(require_dashboard)])
def system_settings(request: Request):
    st = request.app.state
    s = st.settings
    return {
        "app_env": s.app_env,
        "api_host": s.api_host,
        "api_port": s.api_port,
        "storage_backend": s.storage_backend,
        "operating_mode": s.operating_mode,
        "real_remediation_enabled": s.real_remediation_enabled,
        "metrics_retention_days": s.metrics_retention_days,
        "agent_stale_seconds": s.agent_stale_seconds,
        "rate_limit_per_minute": s.rate_limit_per_minute,
        "baseline_min_samples": s.baseline_min_samples,
        "llm_provider": s.llm_provider,
        "llm_configured": bool(s.groq_api_key),
        "action_catalog": ACTION_CATALOG,
        "calibration": get_calibration_summary(st.store),
    }


@router.get("/audit", dependencies=[Depends(require_dashboard)])
def audit_logs(request: Request, limit: int = Query(100, ge=1, le=500)):
    store, _, _ = _ctx(request)
    return {"logs": store.list_audit_logs(limit=limit)}


# ---- Phase 8: Live WebSocket Stream ----
@ws_router.websocket("/ws/live")
async def ws_live(websocket: WebSocket, api_key: str = Query(default="")):
    st = websocket.app.state
    if not constant_time_equal(api_key, st.settings.dashboard_api_key):
        await websocket.close(code=1008, reason="Unauthorized")
        return
    await st.live_hub.connect(websocket)
    try:
        await websocket.send_json(
            {
                "type": "connected",
                "payload": {
                    "operating_mode": st.settings.operating_mode,
                    "simulator_running": st.simulator.running,
                },
            }
        )
        while True:
            # Keep connection open; ignore ping/keepalive text
            await websocket.receive_text()
    except WebSocketDisconnect:
        st.live_hub.disconnect(websocket)
    except Exception:
        st.live_hub.disconnect(websocket)
