"""Host-Guest Contention Attribution (Addendum C.4).

Correlates an Ubuntu VirtualBox guest VM's slowdown with Windows host resource
load and top host processes to detect noisy-neighbour contention. Always states
clearly that the VM shares the physical resources of its host.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional
import numpy as np

from ..database.store import utcnow


def analyze_host_guest_contention(
    store: Any,
    machine_id: str,
    window_minutes: int = 15,
) -> dict[str, Any]:
    """Evaluate noisy-neighbour contention between a VM guest and its physical host."""
    machine = store.get_machine(machine_id)
    if not machine:
        return {"found": False, "machine_id": machine_id}

    host_id = machine.get("host_machine_id")
    guests = [m for m in store.list_machines() if m.get("host_machine_id") == machine_id]
    since = utcnow() - timedelta(minutes=window_minutes)

    if not host_id and not guests:
        return {
            "found": True,
            "machine_id": machine_id,
            "has_host_guest_link": False,
            "shares_physical_resources": False,
            "contention_detected": False,
            "disclosure": "No physical host/VM relationship registered for this machine.",
            "cited_evidence_ids": [machine_id],
        }

    # Resolve the host and guest pair
    if host_id:
        host = store.get_machine(host_id)
        guest = machine
    else:
        host = machine
        guest = guests[0]

    if not host:
        return {
            "found": True,
            "machine_id": machine_id,
            "has_host_guest_link": True,
            "shares_physical_resources": True,
            "contention_detected": False,
            "disclosure": f"Guest shares physical resources with host {host_id} (host record unavailable).",
            "cited_evidence_ids": [machine_id],
        }

    host_rows = store.metric_history(host["machine_id"], since, limit=120)
    guest_rows = store.metric_history(guest["machine_id"], since, limit=120)
    host_latest = host_rows[-1] if host_rows else store.latest_metric(host["machine_id"])
    guest_latest = guest_rows[-1] if guest_rows else store.latest_metric(guest["machine_id"])

    cited_ids: list[str] = [host["machine_id"], guest["machine_id"]]
    if host_latest and host_latest.get("evidence_id"):
        cited_ids.append(host_latest["evidence_id"])
    if guest_latest and guest_latest.get("evidence_id"):
        cited_ids.append(guest_latest["evidence_id"])

    cpu_corr: Optional[float] = None
    ram_corr: Optional[float] = None
    co_spike_ratio = 0.0
    n = min(len(host_rows), len(guest_rows))
    if n >= 3:
        h_cpu = np.asarray([float(r["cpu_percent"]) for r in host_rows[-n:]], dtype=float)
        g_cpu = np.asarray([float(r["cpu_percent"]) for r in guest_rows[-n:]], dtype=float)
        h_ram = np.asarray([float(r["ram_percent"]) for r in host_rows[-n:]], dtype=float)
        g_ram = np.asarray([float(r["ram_percent"]) for r in guest_rows[-n:]], dtype=float)
        if np.std(h_cpu) > 0.5 and np.std(g_cpu) > 0.5:
            cpu_corr = round(float(np.corrcoef(h_cpu, g_cpu)[0, 1]), 3)
        if np.std(h_ram) > 0.5 and np.std(g_ram) > 0.5:
            ram_corr = round(float(np.corrcoef(h_ram, g_ram)[0, 1]), 3)
        co_spikes = int(np.sum((h_cpu >= 75.0) & (g_cpu >= 75.0)))
        co_spike_ratio = round(co_spikes / n, 3)

    host_cpu_now = float(host_latest.get("cpu_percent", 0.0)) if host_latest else 0.0
    guest_cpu_now = float(guest_latest.get("cpu_percent", 0.0)) if guest_latest else 0.0
    host_ram_now = float(host_latest.get("ram_percent", 0.0)) if host_latest else 0.0
    guest_ram_now = float(guest_latest.get("ram_percent", 0.0)) if guest_latest else 0.0

    host_procs = (host_latest.get("top_cpu_processes") or []) if host_latest else []
    noisy_neighbours = [
        p for p in host_procs if float(p.get("cpu_percent", 0.0)) >= 20.0
    ]

    contention = bool(
        (host_cpu_now >= 75.0 and guest_cpu_now >= 70.0)
        or (host_ram_now >= 80.0 and guest_ram_now >= 75.0)
        or (cpu_corr is not None and cpu_corr >= 0.65 and host_cpu_now >= 65.0)
        or co_spike_ratio >= 0.4
    )

    attribution = "noisy_neighbour_host_contention" if contention else "independent_or_low_contention"
    return {
        "found": True,
        "machine_id": machine_id,
        "has_host_guest_link": True,
        "shares_physical_resources": True,
        "host_machine_id": host["machine_id"],
        "host_hostname": host["hostname"],
        "guest_machine_id": guest["machine_id"],
        "guest_hostname": guest["hostname"],
        "contention_detected": contention,
        "attribution": attribution,
        "cpu_correlation": cpu_corr,
        "ram_correlation": ram_corr,
        "co_spike_ratio": co_spike_ratio,
        "host_cpu_percent": host_cpu_now,
        "guest_cpu_percent": guest_cpu_now,
        "host_top_processes": host_procs[:3],
        "noisy_neighbour_processes": noisy_neighbours[:3],
        "disclosure": (
            f"Virtual guest '{guest['hostname']}' shares the physical hardware of host "
            f"'{host['hostname']}' ({host['machine_id']}); it is not an independent server."
        ),
        "cited_evidence_ids": cited_ids,
    }
