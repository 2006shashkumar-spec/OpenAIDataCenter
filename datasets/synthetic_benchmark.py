"""Reproducible labelled synthetic benchmark generator (data_source='SIMULATED').

Generates realistic multi-scenario time series with ground-truth anomaly and
future-breach labels for honest chronological evaluation without data leakage.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import numpy as np


def _make_sample(
    ts: datetime,
    cpu: float,
    ram: float,
    disk: float,
    net_s: float,
    net_r: float,
    is_anomaly: bool,
    scenario: str,
) -> dict[str, Any]:
    return {
        "timestamp": ts,
        "data_source": "SIMULATED",
        "cpu_percent": round(float(np.clip(cpu, 0.5, 100.0)), 2),
        "ram_percent": round(float(np.clip(ram, 5.0, 100.0)), 2),
        "disk_percent": round(float(np.clip(disk, 5.0, 100.0)), 2),
        "net_bytes_sent": int(max(0.0, net_s * 5)),
        "net_bytes_recv": int(max(0.0, net_r * 5)),
        "net_sent_per_sec": round(max(0.0, net_s), 2),
        "net_recv_per_sec": round(max(0.0, net_r), 2),
        "load_avg_1m": round(max(0.05, cpu / 25.0), 2),
        "temperature_c": None,
        "label_is_anomaly": bool(is_anomaly),
        "label_scenario": scenario,
    }


def generate_labelled_benchmark(seed: int = 42) -> list[dict[str, Any]]:
    """Return 6 labelled synthetic episodes (30 baseline + 50 evaluation points each)."""
    rng = np.random.default_rng(seed)
    t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    episodes: list[dict[str, Any]] = []

    def _baseline(n: int, cpu_mu: float, ram_mu: float, disk_mu: float, scenario: str, step_offset: int):
        rows = []
        for i in range(n):
            ts = t0 + timedelta(seconds=5 * (step_offset + i))
            diurnal = 3.0 * np.sin(i / 6.0)
            cpu = cpu_mu + diurnal + rng.normal(0, 2.2)
            ram = ram_mu + 0.8 * np.cos(i / 8.0) + rng.normal(0, 1.0)
            disk = disk_mu + rng.normal(0, 0.2)
            net_s = 12000 + rng.normal(0, 1800)
            net_r = 25000 + rng.normal(0, 2500)
            rows.append(_make_sample(ts, cpu, ram, disk, net_s, net_r, False, scenario))
        return rows

    # 1. Normal diurnal (all negative ground truth — tests false positives)
    ep1 = _baseline(80, 24.0, 42.0, 50.0, "normal_diurnal", 0)
    episodes.append({"episode_id": "ep_normal_diurnal", "train_split": 30, "samples": ep1})

    # 2. Memory leak (ramp from 44% -> 96% starting at step 35)
    ep2 = _baseline(35, 22.0, 44.0, 52.0, "memory_leak", 0)
    for i in range(45):
        ts = t0 + timedelta(seconds=5 * (35 + i))
        ram = 46.0 + (i * 1.18) + rng.normal(0, 0.8)
        cpu = 24.0 + (i * 0.25) + rng.normal(0, 2.0)
        is_anom = ram >= 62.0  # clear sustained departure from 44% baseline
        ep2.append(_make_sample(ts, cpu, ram, 52.0, 13000 + rng.normal(0, 1500), 26000, is_anom, "memory_leak"))
    episodes.append({"episode_id": "ep_memory_leak", "train_split": 30, "samples": ep2})

    # 3. CPU spike storm (bursts of 84-98% CPU + network burst)
    ep3 = _baseline(35, 20.0, 38.0, 48.0, "cpu_spike_storm", 0)
    for i in range(45):
        ts = t0 + timedelta(seconds=5 * (35 + i))
        burst = 10 <= i <= 25 or 32 <= i <= 40
        cpu = rng.uniform(84, 98) if burst else 21.0 + rng.normal(0, 2.5)
        net_s = rng.uniform(90000, 180000) if burst else 12000 + rng.normal(0, 1500)
        ep3.append(_make_sample(ts, cpu, 41.0 + rng.normal(0, 1.2), 48.0, net_s, 28000, burst, "cpu_spike_storm"))
    episodes.append({"episode_id": "ep_cpu_spike_storm", "train_split": 30, "samples": ep3})

    # 4. Disk fill (steady climb from 55% -> 95%)
    ep4 = _baseline(35, 18.0, 40.0, 55.0, "disk_fill", 0)
    for i in range(45):
        ts = t0 + timedelta(seconds=5 * (35 + i))
        disk = 56.0 + i * 0.9 + rng.normal(0, 0.2)
        is_anom = disk >= 68.0
        ep4.append(_make_sample(ts, 19.0 + rng.normal(0, 2.0), 40.5, disk, 11000, 24000, is_anom, "disk_fill"))
    episodes.append({"episode_id": "ep_disk_fill", "train_split": 30, "samples": ep4})

    # 5. Noisy non-critical oscillation (tests robustness against moderate harmless jitter)
    ep5 = _baseline(30, 30.0, 48.0, 54.0, "noisy_harmless", 0)
    for i in range(50):
        ts = t0 + timedelta(seconds=5 * (30 + i))
        cpu = 31.0 + 7.0 * np.sin(i / 2.0) + rng.normal(0, 3.0)
        ram = 49.0 + rng.normal(0, 1.8)
        ep5.append(_make_sample(ts, cpu, ram, 54.0, 14000 + rng.normal(0, 3000), 27000, False, "noisy_harmless"))
    episodes.append({"episode_id": "ep_noisy_harmless", "train_split": 30, "samples": ep5})

    # 6. Host-VM contention (CPU + RAM simultaneous surge)
    ep6 = _baseline(35, 25.0, 45.0, 50.0, "host_vm_contention", 0)
    for i in range(45):
        ts = t0 + timedelta(seconds=5 * (35 + i))
        fault = 12 <= i <= 32
        cpu = rng.uniform(76, 94) if fault else 26.0 + rng.normal(0, 2.0)
        ram = rng.uniform(78, 91) if fault else 46.0 + rng.normal(0, 1.0)
        ep6.append(_make_sample(ts, cpu, ram, 50.0, 45000 if fault else 12000, 65000 if fault else 25000, fault, "host_vm_contention"))
    episodes.append({"episode_id": "ep_host_vm_contention", "train_split": 30, "samples": ep6})

    return episodes
