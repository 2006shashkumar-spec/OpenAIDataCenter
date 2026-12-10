"""Root Cause Agent: synthesizes evidence into ranked hypotheses with stored evidence citations."""
from __future__ import annotations

from typing import Any


def _maybe_llm_narrative(settings: Any, context_summary: str) -> str | None:
    """Optionally ask Groq for a concise operator explanation grounded in tool evidence."""
    if not getattr(settings, "groq_api_key", ""):
        return None
    try:
        from langchain_groq import ChatGroq
        llm = ChatGroq(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            temperature=0.1,
            max_tokens=220,
        )
        prompt = (
            "You are an SRE Root Cause Analyst. Summarize the most likely root cause in 2-3 "
            "concise sentences using ONLY the facts below. Cite the evidence IDs in brackets. "
            "Never invent missing sensors or metrics.\n\n"
            f"{context_summary}"
        )
        resp = llm.invoke(prompt)
        return str(getattr(resp, "content", "")).strip() or None
    except Exception:
        return None


def run_root_cause_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    mon = state.get("monitoring_report", {})
    anom = state.get("anomaly_report", {})
    corr = state.get("correlation_report", {})
    trace = list(state.get("reasoning_trace", []))
    if not mon.get("found"):
        return {"root_cause_report": {"hypotheses": []}, "reasoning_trace": trace}

    latest = mon.get("latest_metric") or {}
    health = mon.get("health", {})
    base_cited = list(
        dict.fromkeys(
            list(mon.get("cited_evidence_ids", []))
            + list(anom.get("cited_evidence_ids", []))
            + list(corr.get("cited_evidence_ids", []))
        )
    )
    hypotheses: list[dict[str, Any]] = []

    cpu = latest.get("cpu_percent")
    ram = latest.get("ram_percent")
    disk = latest.get("disk_percent")
    net_s = latest.get("net_sent_per_sec")
    net_r = latest.get("net_recv_per_sec")
    top_cpu = latest.get("top_cpu_processes") or []
    top_mem = latest.get("top_mem_processes") or []

    if health.get("status") == "OFFLINE":
        hypotheses.append(
            {
                "cause": "Agent heartbeat lost or host network disconnected",
                "category": "availability",
                "confidence": 0.9,
                "evidence": health.get("reasons", []),
                "cited_evidence_ids": base_cited,
            }
        )

    if cpu is not None and (cpu >= 80 or anom.get("z_scores", {}).get("cpu_percent", 0) >= 2.5):
        lead = top_cpu[0] if top_cpu else None
        ev = [f"CPU={cpu:.1f}%"]
        if lead:
            ev.append(f"Top CPU process: {lead['name']} (pid {lead['pid']}, {lead['cpu_percent']:.1f}%)")
        if corr.get("shared_host_contention"):
            ev.append("Co-located host/VM CPU contention detected")
        hypotheses.append(
            {
                "cause": (
                    f"CPU saturation driven by '{lead['name']}'"
                    if lead
                    else "Elevated CPU workload or host-VM contention"
                ),
                "category": "cpu_saturation",
                "confidence": 0.85 if lead else 0.72,
                "evidence": ev,
                "cited_evidence_ids": base_cited,
            }
        )

    if ram is not None and (ram >= 85 or anom.get("z_scores", {}).get("ram_percent", 0) >= 2.5):
        lead = top_mem[0] if top_mem else None
        ev = [f"RAM={ram:.1f}%"]
        if lead:
            ev.append(f"Top memory process: {lead['name']} (pid {lead['pid']}, {lead['memory_percent']:.1f}%)")
        hypotheses.append(
            {
                "cause": (
                    f"Memory pressure / leak in '{lead['name']}'"
                    if lead
                    else "Sustained memory pressure approaching capacity"
                ),
                "category": "memory_pressure",
                "confidence": 0.84 if lead else 0.7,
                "evidence": ev,
                "cited_evidence_ids": base_cited,
            }
        )

    if disk is not None and (disk >= 85 or anom.get("z_scores", {}).get("disk_percent", 0) >= 2.5):
        hypotheses.append(
            {
                "cause": "Disk space exhaustion (log accumulation or cache growth)",
                "category": "disk_pressure",
                "confidence": 0.82,
                "evidence": [f"Disk={disk:.1f}%"],
                "cited_evidence_ids": base_cited,
            }
        )

    if (net_s is not None and anom.get("z_scores", {}).get("net_sent_per_sec", 0) >= 3.0) or (
        net_r is not None and anom.get("z_scores", {}).get("net_recv_per_sec", 0) >= 3.0
    ):
        hypotheses.append(
            {
                "cause": "Network congestion / abnormal traffic surge",
                "category": "network_congestion",
                "confidence": 0.76,
                "evidence": [f"net_sent_per_sec={net_s}, net_recv_per_sec={net_r}"],
                "cited_evidence_ids": base_cited,
            }
        )

    if not hypotheses and anom.get("is_anomaly"):
        contribs = list(anom.get("feature_contributions", {}).items())[:2]
        hypotheses.append(
            {
                "cause": "Multivariate deviation from per-machine baseline",
                "category": "multivariate_anomaly",
                "confidence": 0.68,
                "evidence": anom.get("reasons", []) + [f"driver={k} ({v:.0%})" for k, v in contribs],
                "cited_evidence_ids": base_cited,
            }
        )

    if not hypotheses:
        hypotheses.append(
            {
                "cause": "No active fault detected; machine operating within baseline",
                "category": "healthy",
                "confidence": 0.95,
                "evidence": health.get("reasons", ["Metrics normal"]),
                "cited_evidence_ids": base_cited,
            }
        )

    hypotheses.sort(key=lambda h: h["confidence"], reverse=True)
    primary = hypotheses[0]
    context_str = (
        f"Host: {mon['hostname']} ({mon['data_source']}), Health: {health.get('status')}, "
        f"Temperature: {health.get('temperature')}, Primary hypothesis: {primary['cause']}, "
        f"Evidence IDs: {', '.join(base_cited[:6])}, Evidence: {'; '.join(primary['evidence'])}"
    )
    llm_note = _maybe_llm_narrative(ctx["settings"], context_str)

    report = {
        "primary_cause": primary["cause"],
        "primary_category": primary["category"],
        "confidence": primary["confidence"],
        "hypotheses": hypotheses,
        "llm_narrative": llm_note,
        "cited_evidence_ids": base_cited,
    }
    trace.append(
        {
            "agent": "root_cause",
            "status": "completed",
            "summary": f"Primary hypothesis ({primary['confidence']:.0%}): {primary['cause']}.",
            "evidence": primary["evidence"],
            "cited_evidence_ids": base_cited,
        }
    )
    return {"root_cause_report": report, "reasoning_trace": trace}
