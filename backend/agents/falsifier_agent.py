"""Information-Gain Investigation & Falsifier Agent (Addendum C.3).

When root-cause hypotheses are ambiguous (or to rigorously stress-test the
top-ranked hypothesis), selects the highest-information-gain safe read-only check,
executes it against stored evidence, and tries to disprove the leading cause.
"""
from __future__ import annotations

import math
from typing import Any
import numpy as np

from ..database.store import new_id, utcnow
from ..services.contention import analyze_host_guest_contention


def _hypothesis_entropy(hypotheses: list[dict[str, Any]]) -> float:
    confs = [max(0.01, float(h.get("confidence", 0.1))) for h in hypotheses]
    total = sum(confs) or 1.0
    probs = [c / total for c in confs]
    return round(-sum(p * math.log2(p) for p in probs if p > 0), 4)


def _select_information_gain_checks(
    hypotheses: list[dict[str, Any]],
    mon: dict[str, Any],
) -> list[dict[str, Any]]:
    """Score safe read-only diagnostic checks by expected hypothesis separation."""
    cats = {h.get("category") for h in hypotheses}
    has_host_link = bool(mon.get("host_machine_id") or mon.get("guest_machines"))
    has_services = bool((mon.get("latest_metric") or {}).get("service_status"))

    candidates = [
        {
            "check_id": "check_process_cpu_dominance",
            "description": "Inspect top CPU process concentration to separate local runaway process vs systemic load.",
            "info_gain_bits": 0.78 if "cpu_saturation" in cats or len(cats) > 1 else 0.32,
            "why_chosen": "Separates single-process CPU runaway from multi-process or host-level contention.",
        },
        {
            "check_id": "check_memory_growth_slope",
            "description": "Measure RAM trend slope over recent window to separate sustained leak from steady usage.",
            "info_gain_bits": 0.74 if "memory_pressure" in cats or len(cats) > 1 else 0.28,
            "why_chosen": "Distinguishes monotonic memory leaks from static high allocation.",
        },
        {
            "check_id": "check_host_guest_contention",
            "description": "Correlate Windows host load/processes with Ubuntu VM slowdown.",
            "info_gain_bits": 0.86 if has_host_link else 0.10,
            "why_chosen": (
                "Host-guest link exists; checks whether host noisy-neighbour load explains guest slowdown."
                if has_host_link
                else "Low gain: no host-guest virtualization link registered."
            ),
        },
        {
            "check_id": "check_service_health",
            "description": "Inspect Ubuntu systemd service_status entries for inactive/failed daemons.",
            "info_gain_bits": 0.65 if has_services else 0.12,
            "why_chosen": (
                "Service status telemetry available; checks for failed critical daemons."
                if has_services
                else "Low gain: service_status not reported for this host."
            ),
        },
    ]
    candidates.sort(key=lambda c: c["info_gain_bits"], reverse=True)
    return candidates[:2]


def _execute_readonly_check(
    check_id: str,
    mon: dict[str, Any],
    store: Any,
) -> tuple[str, list[str]]:
    latest = mon.get("latest_metric") or {}
    history = mon.get("history") or []
    cited: list[str] = []
    if latest.get("evidence_id"):
        cited.append(latest["evidence_id"])
    else:
        cited.append(mon["machine_id"])

    if check_id == "check_process_cpu_dominance":
        procs = latest.get("top_cpu_processes") or []
        if procs:
            lead = procs[0]
            return (
                f"Lead process '{lead['name']}' (pid {lead['pid']}) consumes {lead['cpu_percent']}% CPU "
                f"(total host CPU={latest.get('cpu_percent')}%).",
                cited,
            )
        return f"No dominant top CPU process reported (host CPU={latest.get('cpu_percent')}%).", cited

    if check_id == "check_memory_growth_slope":
        rams = [float(r["ram_percent"]) for r in history[-15:] if r.get("ram_percent") is not None]
        if len(rams) >= 3:
            slope = float(np.polyfit(np.arange(len(rams)), rams, 1)[0])
            direction = "rising" if slope > 0.2 else ("falling" if slope < -0.2 else "flat")
            return f"RAM trend over last {len(rams)} samples is {direction} (slope={slope:+.3f}%/sample).", cited
        return f"Only {len(rams)} RAM samples available; trend slope inconclusive.", cited

    if check_id == "check_host_guest_contention":
        cont = analyze_host_guest_contention(store, mon["machine_id"])
        cited.extend(cont.get("cited_evidence_ids", []))
        return (
            f"Host-guest contention={cont.get('contention_detected')} "
            f"(cpu_corr={cont.get('cpu_correlation')}, disclosure={cont.get('disclosure')})",
            list(dict.fromkeys(cited)),
        )

    if check_id == "check_service_health":
        svcs = latest.get("service_status") or []
        inactive = [s["name"] for s in svcs if s.get("status") == "inactive"]
        if inactive:
            return f"Inactive service(s) detected: {', '.join(inactive)}.", cited
        return f"Checked {len(svcs)} service(s); none reported inactive.", cited

    return "Check completed with no extra signal.", cited


def run_falsifier_agent(state: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Select information-gain checks and attempt to falsify the #1 hypothesis."""
    mon = state.get("monitoring_report", {})
    anom = state.get("anomaly_report", {})
    rc = state.get("root_cause_report", {})
    trace = list(state.get("reasoning_trace", []))
    store = ctx["store"]

    if not mon.get("found"):
        return {"falsification_report": {"skipped": True}, "reasoning_trace": trace}

    hypotheses = list(rc.get("hypotheses") or [])
    if not hypotheses:
        return {"falsification_report": {"skipped": True}, "reasoning_trace": trace}

    entropy_before = _hypothesis_entropy(hypotheses)
    selected = _select_information_gain_checks(hypotheses, mon)
    checks_performed: list[dict[str, Any]] = []
    all_cited: list[str] = []

    for chk in selected:
        finding, cited = _execute_readonly_check(chk["check_id"], mon, store)
        ev_id = new_id("ev-chk")
        store.register_evidence(
            ev_id,
            {
                "kind": "diagnostic_check",
                "check_id": chk["check_id"],
                "machine_id": mon["machine_id"],
                "finding": finding,
                "timestamp": utcnow(),
            },
        )
        all_cited.append(ev_id)
        all_cited.extend(cited)
        checks_performed.append(
            {
                "check_id": chk["check_id"],
                "info_gain_bits": chk["info_gain_bits"],
                "why_chosen": chk["why_chosen"],
                "finding": finding,
                "evidence_id": ev_id,
            }
        )

    # Attempt falsification of the top-ranked hypothesis
    top = hypotheses[0]
    cat = top.get("category")
    latest = mon.get("latest_metric") or {}
    history = mon.get("history") or []
    counter_evidence: list[str] = []
    falsified = False

    if cat == "cpu_saturation":
        cpu = float(latest.get("cpu_percent") or 0.0)
        if cpu < 70.0:
            falsified = True
            counter_evidence.append(f"Current CPU is {cpu:.1f}% (< 70%), contradicting active saturation.")
        cont = analyze_host_guest_contention(store, mon["machine_id"])
        if cont.get("contention_detected") and mon.get("host_machine_id"):
            counter_evidence.append(
                f"Host {cont.get('host_hostname')} CPU is {cont.get('host_cpu_percent')}% — "
                "VM saturation may be caused by noisy-neighbour host contention rather than guest workload alone."
            )
    elif cat == "memory_pressure":
        ram = float(latest.get("ram_percent") or 0.0)
        rams = [float(r["ram_percent"]) for r in history[-10:] if r.get("ram_percent") is not None]
        slope = float(np.polyfit(np.arange(len(rams)), rams, 1)[0]) if len(rams) >= 3 else 0.0
        if ram < 75.0 and slope <= 0.0:
            falsified = True
            counter_evidence.append(f"RAM is {ram:.1f}% with non-increasing slope ({slope:+.2f}); leak hypothesis falsified.")
    elif cat == "disk_pressure":
        disk = float(latest.get("disk_percent") or 0.0)
        if disk < 75.0:
            falsified = True
            counter_evidence.append(f"Disk usage is {disk:.1f}% (< 75%), contradicting disk exhaustion.")
    elif cat == "healthy":
        if anom.get("is_anomaly") or mon.get("open_alerts"):
            falsified = True
            counter_evidence.append("Active anomaly or open alert contradicts 'healthy' baseline claim.")

    if not counter_evidence:
        counter_evidence.append("Falsification checks found no contradicting telemetry; top hypothesis survived.")

    cited_unique = list(dict.fromkeys(all_cited))
    verdict = "FALSIFIED" if falsified else "SURVIVED_FALSIFICATION"
    report = {
        "top_hypothesis": top.get("cause"),
        "entropy_before_bits": entropy_before,
        "checks_performed": checks_performed,
        "falsification_attempted": True,
        "falsified": falsified,
        "verdict": verdict,
        "counter_evidence": counter_evidence,
        "cited_evidence_ids": cited_unique,
    }
    trace.append(
        {
            "agent": "falsifier",
            "status": "completed",
            "summary": (
                f"Selected {len(checks_performed)} info-gain check(s) (H={entropy_before} bits); "
                f"top cause {verdict}."
            ),
            "evidence": [c["finding"] for c in checks_performed] + counter_evidence,
            "cited_evidence_ids": cited_unique,
        }
    )
    return {"falsification_report": report, "reasoning_trace": trace}
