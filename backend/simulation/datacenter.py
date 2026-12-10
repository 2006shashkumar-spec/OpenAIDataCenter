"""Phase 7 Data-Center Simulator (strictly tagged data_source='SIMULATED').

Simulates a 5-node tiered topology (web -> api -> db/cache + worker) with
realistic baseline workloads, fault injection, cascading degradation, and
Safety-Engine-gated simulated remediation.
"""
from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Optional
import numpy as np

from ..database.store import utcnow
from ..security.auth import hash_token, new_agent_token
from ..services.ingestion import process_metric_sample
from .calibration import ACTION_PREDICTED_DELTA, record_action_calibration
from .cut_point import compute_failure_chain_cut_point

SIM_TOPOLOGY: list[dict[str, Any]] = [
    {"machine_id": "sim-web-01", "hostname": "sim-web-01", "role": "frontend", "rack": "rack-a", "depends_on": ["sim-api-01"], "base_cpu": 24.0, "base_ram": 40.0, "base_disk": 42.0},
    {"machine_id": "sim-api-01", "hostname": "sim-api-01", "role": "api", "rack": "rack-a", "depends_on": ["sim-db-01", "sim-cache-01"], "base_cpu": 32.0, "base_ram": 48.0, "base_disk": 46.0},
    {"machine_id": "sim-db-01", "hostname": "sim-db-01", "role": "database", "rack": "rack-b", "depends_on": [], "base_cpu": 36.0, "base_ram": 58.0, "base_disk": 62.0},
    {"machine_id": "sim-cache-01", "hostname": "sim-cache-01", "role": "cache", "rack": "rack-b", "depends_on": [], "base_cpu": 18.0, "base_ram": 52.0, "base_disk": 35.0},
    {"machine_id": "sim-worker-01", "hostname": "sim-worker-01", "role": "worker", "rack": "rack-c", "depends_on": ["sim-db-01"], "base_cpu": 28.0, "base_ram": 44.0, "base_disk": 50.0},
]

VALID_FAULTS = {
    "cpu_saturation",
    "memory_leak",
    "disk_pressure",
    "network_congestion",
    "cascading_db_slowdown",
}


@dataclass
class ActiveFault:
    fault_type: str
    target_machine_id: str
    intensity: float = 1.0
    ticks_elapsed: int = 0


class DataCenterSimulator:
    """Manages simulated nodes, fault states, and periodic or manual stepping."""

    def __init__(self, seed: int = 7) -> None:
        self._rng = np.random.default_rng(seed)
        self.tick_count: int = 0
        self.running: bool = False
        self.interval_seconds: float = 3.0
        self.active_faults: dict[str, ActiveFault] = {}
        self.net_totals: dict[str, list[int]] = {
            n["machine_id"]: [1_000_000, 2_000_000] for n in SIM_TOPOLOGY
        }
        self._task: Optional[asyncio.Task] = None

    def ensure_nodes_registered(self, store: Any) -> list[dict[str, Any]]:
        nodes: list[dict[str, Any]] = []
        for spec in SIM_TOPOLOGY:
            mid = spec["machine_id"]
            existing = store.get_machine(mid)
            if existing is None:
                doc = {
                    "machine_id": mid,
                    "hostname": spec["hostname"],
                    "os_name": f"Simulated Linux ({spec['role']})",
                    "platform": "simulated",
                    "data_source": "SIMULATED",
                    "host_machine_id": None,
                    "rack": spec["rack"],
                    "role": spec["role"],
                    "depends_on": spec["depends_on"],
                    "token_hash": hash_token(new_agent_token()),
                    "registered_at": utcnow(),
                    "last_seen": None,
                }
                store.create_machine(doc)
                nodes.append(doc)
            else:
                nodes.append(existing)
        return nodes

    def inject_fault(self, target_machine_id: str, fault_type: str, intensity: float = 1.0) -> dict[str, Any]:
        if fault_type not in VALID_FAULTS:
            raise ValueError(f"Unsupported fault_type '{fault_type}'. Choose from {sorted(VALID_FAULTS)}")
        known = {n["machine_id"] for n in SIM_TOPOLOGY}
        if target_machine_id not in known:
            raise ValueError(f"Unknown simulated node '{target_machine_id}'")
        fault = ActiveFault(
            fault_type=fault_type,
            target_machine_id=target_machine_id,
            intensity=max(0.3, min(2.0, float(intensity))),
        )
        self.active_faults[target_machine_id] = fault
        return {
            "target_machine_id": target_machine_id,
            "fault_type": fault_type,
            "intensity": fault.intensity,
        }

    def clear_fault(self, target_machine_id: str) -> bool:
        return self.active_faults.pop(target_machine_id, None) is not None

    def reset(self) -> None:
        self.active_faults.clear()

    def _synthesize_sample(self, spec: dict[str, Any], ts) -> dict[str, Any]:
        mid = spec["machine_id"]
        wave = 3.5 * math.sin((self.tick_count + len(mid)) / 5.0)
        cpu = spec["base_cpu"] + wave + float(self._rng.normal(0, 2.0))
        ram = spec["base_ram"] + 1.0 * math.cos(self.tick_count / 7.0) + float(self._rng.normal(0, 0.8))
        disk = spec["base_disk"] + float(self._rng.normal(0, 0.2))
        net_s = 18000.0 + float(self._rng.normal(0, 2500))
        net_r = 32000.0 + float(self._rng.normal(0, 3500))
        top_proc = f"{spec['role']}-srv"

        fault = self.active_faults.get(mid)
        if fault:
            fault.ticks_elapsed += 1
            k = fault.intensity
            if fault.fault_type == "cpu_saturation":
                cpu = 89.0 + min(9.5, 4.0 * k) + float(self._rng.normal(0, 1.5))
                top_proc = "compute-worker"
            elif fault.fault_type == "memory_leak":
                ram = min(98.5, spec["base_ram"] + fault.ticks_elapsed * 4.5 * k)
                cpu += 10.0 * k
                top_proc = "cache-allocator"
            elif fault.fault_type == "disk_pressure":
                disk = min(98.5, spec["base_disk"] + fault.ticks_elapsed * 4.0 * k)
                top_proc = "journal-writer"
            elif fault.fault_type == "network_congestion":
                net_s *= 12.0 * k
                net_r *= 14.0 * k
                cpu += 18.0 * k
                top_proc = "ingress-proxy"
            elif fault.fault_type == "cascading_db_slowdown":
                cpu = min(99.0, 88.0 * k + float(self._rng.normal(0, 2.0)))
                ram = min(96.0, spec["base_ram"] + 26.0 * k)
                top_proc = "postgres-sim"

        # Propagate cascading_db_slowdown to dependent services (api, web, worker)
        db_fault = self.active_faults.get("sim-db-01")
        if db_fault and db_fault.fault_type == "cascading_db_slowdown" and "sim-db-01" in spec["depends_on"]:
            cpu += 38.0 * db_fault.intensity
            ram += 20.0 * db_fault.intensity
            net_r *= 3.5

        if "sim-api-01" in spec["depends_on"] and db_fault and db_fault.fault_type == "cascading_db_slowdown":
            cpu += 28.0 * db_fault.intensity
            net_s *= 2.5

        cpu = round(float(np.clip(cpu, 1.0, 99.8)), 2)
        ram = round(float(np.clip(ram, 5.0, 99.5)), 2)
        disk = round(float(np.clip(disk, 5.0, 99.5)), 2)
        net_s = round(max(100.0, net_s), 2)
        net_r = round(max(100.0, net_r), 2)

        self.net_totals[mid][0] += int(net_s * 5)
        self.net_totals[mid][1] += int(net_r * 5)

        return {
            "timestamp": ts,
            "cpu_percent": cpu,
            "ram_percent": ram,
            "disk_percent": disk,
            "net_bytes_sent": self.net_totals[mid][0],
            "net_bytes_recv": self.net_totals[mid][1],
            "net_sent_per_sec": net_s,
            "net_recv_per_sec": net_r,
            "uptime_seconds": 86400 + self.tick_count * 5,
            "load_avg_1m": round(cpu / 22.0, 2),
            "temperature_c": None,  # Simulated nodes have no physical thermal sensor
            "top_cpu_processes": [
                {"name": top_proc, "pid": 1001, "cpu_percent": round(cpu * 0.65, 2), "memory_percent": round(ram * 0.35, 2)},
                {"name": "systemd", "pid": 1, "cpu_percent": 1.2, "memory_percent": 1.8},
            ],
            "top_mem_processes": [
                {"name": top_proc, "pid": 1001, "cpu_percent": round(cpu * 0.65, 2), "memory_percent": round(ram * 0.55, 2)},
            ],
        }

    def step(
        self,
        store: Any,
        detector: Any,
        alert_service: Any,
        live_hub: Any = None,
        steps: int = 1,
        backfill_interval_sec: int = 5,
    ) -> dict[str, Any]:
        """Advance the simulated data center by `steps` ticks."""
        nodes = {m["machine_id"]: m for m in self.ensure_nodes_registered(store)}
        base_now = utcnow()
        last_alerts: list[dict[str, Any]] = []

        for s_idx in range(steps):
            self.tick_count += 1
            # When stepping multiple ticks at once (e.g. warmup), space timestamps chronologically
            offset = (steps - 1 - s_idx) * backfill_interval_sec
            ts = base_now - timedelta(seconds=offset)
            for spec in SIM_TOPOLOGY:
                machine = nodes[spec["machine_id"]]
                sample = self._synthesize_sample(spec, ts)
                res = process_metric_sample(
                    store, detector, alert_service, machine, sample, live_hub=live_hub, now=ts
                )
                last_alerts.extend(res["alerts"]["active"])

        if live_hub is not None:
            live_hub.broadcast_sync("simulator", self.status())

        return {
            "tick_count": self.tick_count,
            "steps_executed": steps,
            "active_faults": [
                {"machine_id": f.target_machine_id, "fault_type": f.fault_type, "intensity": f.intensity, "ticks_elapsed": f.ticks_elapsed}
                for f in self.active_faults.values()
            ],
            "alerts_triggered": len(last_alerts),
        }

    def apply_remediation(
        self,
        machine_id: str,
        action_id: str,
        settings: Any,
        store: Any,
        safety: Any,
        human_approved: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Execute a simulated remediation ONLY if SafetyEngine permits it."""
        machine = store.get_machine(machine_id)
        if not machine:
            raise ValueError(f"Unknown machine '{machine_id}'")
        decision = safety.evaluate(settings, store, machine, action_id, human_approved=human_approved, actor=actor)
        if not decision.allowed_to_execute:
            return {"executed": False, "safety_decision": decision.to_dict()}

        if machine.get("data_source") == "SIMULATED":
            pre_latest = store.latest_metric(machine_id)
            metric_key, _ = ACTION_PREDICTED_DELTA.get(action_id, ("cpu_percent", -20.0))
            pre_val = float(pre_latest.get(metric_key, 50.0)) if pre_latest else 50.0
            cleared = self.clear_fault(machine_id)
            # Advance 1 simulated tick to measure immediate post-action outcome for Calibration Ledger
            post_sample = None
            for spec in SIM_TOPOLOGY:
                if spec["machine_id"] == machine_id:
                    post_sample = self._synthesize_sample(spec, utcnow())
                    break
            post_val = float(post_sample.get(metric_key, pre_val)) if post_sample else pre_val
            cal = record_action_calibration(store, action_id, machine_id, pre_val, post_val, metric_key)
            store.audit_log(
                "datacenter-simulator",
                "simulated_remediation_executed",
                {"machine_id": machine_id, "action_id": action_id, "fault_cleared": cleared, "calibration_error": cal["absolute_error"]},
            )
            return {
                "executed": True,
                "fault_cleared": cleared,
                "calibration_record": cal,
                "safety_decision": decision.to_dict(),
                "message": f"Executed '{action_id}' on SIMULATED node {machine_id}.",
            }

        # Controlled REAL execution logs approved action without invoking arbitrary shell commands
        store.audit_log(
            "safety-controller",
            "controlled_remediation_dispatched",
            {"machine_id": machine_id, "action_id": action_id, "actor": actor},
        )
        return {
            "executed": True,
            "safety_decision": decision.to_dict(),
            "message": f"Controlled remediation '{action_id}' recorded and dispatched for {machine_id}.",
        }

    async def _loop(self, app_state: Any) -> None:
        while self.running:
            try:
                self.step(
                    app_state.store,
                    app_state.detector,
                    app_state.alert_service,
                    live_hub=app_state.live_hub,
                    steps=1,
                )
            except Exception:
                pass
            await asyncio.sleep(self.interval_seconds)

    def start(self, app_state: Any, interval_seconds: float = 3.0) -> None:
        self.ensure_nodes_registered(app_state.store)
        self.interval_seconds = max(1.0, float(interval_seconds))
        if not self.running:
            self.running = True
            self._task = asyncio.create_task(self._loop(app_state))

    def stop(self) -> None:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None

    def cut_point(self) -> dict[str, Any]:
        return compute_failure_chain_cut_point(SIM_TOPOLOGY, self.active_faults)

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "tick_count": self.tick_count,
            "interval_seconds": self.interval_seconds,
            "topology": SIM_TOPOLOGY,
            "active_faults": [
                {
                    "machine_id": f.target_machine_id,
                    "fault_type": f.fault_type,
                    "intensity": f.intensity,
                    "ticks_elapsed": f.ticks_elapsed,
                }
                for f in self.active_faults.values()
            ],
            "available_faults": sorted(VALID_FAULTS),
        }
