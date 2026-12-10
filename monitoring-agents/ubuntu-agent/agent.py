"""OpsGenie-Lite Ubuntu / Linux Monitoring Agent (psutil).

Registers once with X-Enrollment-Key, saves bearer token with 0600 permissions,
collects aggregate system metrics + load_avg_1m + systemd service status +
locally redacted top processes, writes a local Egress Audit log, and posts
metrics every few seconds to the OpsGenie-Lite FastAPI backend.

Supports --host-machine-id so VirtualBox Ubuntu guests explicitly report that
they share physical resources with the Windows host.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

import httpx
import psutil

from redactor import redact_payload, redact_text

DEFAULT_TOKEN_FILE = Path.home() / ".opsgenie_ubuntu_agent.json"
DEFAULT_EGRESS_LOG = Path.home() / ".opsgenie_ubuntu_egress.jsonl"
DEFAULT_SERVICES = ("ssh", "cron", "docker", "mongod", "nginx")


def _detect_os_name() -> str:
    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')[:128]
    return f"Linux {platform.release()}"[:128]


def _read_temperature_c() -> Optional[float]:
    """Read Linux thermal sensors if available; return None in VMs without sensors."""
    fn = getattr(psutil, "sensors_temperatures", None)
    if fn is None:
        return None
    try:
        sensors = fn() or {}
        readings = [
            entry.current
            for entries in sensors.values()
            for entry in entries
            if entry.current is not None and -40.0 < entry.current < 150.0
        ]
        return round(sum(readings) / len(readings), 2) if readings else None
    except Exception:
        return None


def _read_load_avg_1m() -> Optional[float]:
    try:
        return round(float(os.getloadavg()[0]), 3)
    except (AttributeError, OSError):
        return None


def collect_service_status(services: Sequence[str] = DEFAULT_SERVICES) -> list[dict[str, str]]:
    """Query systemd service active state without executing arbitrary commands."""
    results: list[dict[str, str]] = []
    for svc in list(services)[:20]:
        clean_name = redact_text(svc, max_len=64)
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", clean_name],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            state = proc.stdout.strip()
            if state in ("active", "activating", "reloading"):
                status = "active"
            elif state in ("inactive", "failed", "deactivating"):
                status = "inactive"
            else:
                status = "unavailable"
        except Exception:
            status = "unavailable"
        results.append({"name": clean_name, "status": status})
    return results


def _collect_top_processes(limit: int = 5) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect minimal process metadata (never cmdline, username, or environ)."""
    procs: list[dict[str, Any]] = []
    for p in psutil.process_iter(attrs=["pid", "name", "cpu_percent", "memory_percent"]):
        try:
            info = p.info
            if info.get("pid") == 0:
                continue
            procs.append(
                {
                    "pid": info["pid"],
                    "name": info.get("name") or "unknown",
                    "cpu_percent": info.get("cpu_percent") or 0.0,
                    "memory_percent": info.get("memory_percent") or 0.0,
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    top_cpu = sorted(procs, key=lambda x: x["cpu_percent"], reverse=True)[:limit]
    top_mem = sorted(procs, key=lambda x: x["memory_percent"], reverse=True)[:limit]
    return top_cpu, top_mem


class MetricCollector:
    """Stateful psutil collector that computes accurate network byte/sec rates."""

    def __init__(self, disk_path: str = "/", services: Sequence[str] = DEFAULT_SERVICES) -> None:
        self.disk_path = disk_path
        self.services = list(services)
        self._prev_net = psutil.net_io_counters()
        self._prev_ts = time.monotonic()
        for p in psutil.process_iter(attrs=["pid"]):
            try:
                p.cpu_percent(interval=None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        psutil.cpu_percent(interval=None)

    def collect(self) -> dict[str, Any]:
        now_mono = time.monotonic()
        dt = max(now_mono - self._prev_ts, 0.1)
        net = psutil.net_io_counters()
        sent_rate = max(0.0, (net.bytes_sent - self._prev_net.bytes_sent) / dt)
        recv_rate = max(0.0, (net.bytes_recv - self._prev_net.bytes_recv) / dt)
        self._prev_net = net
        self._prev_ts = now_mono

        cpu = float(psutil.cpu_percent(interval=0.2))
        ram = float(psutil.virtual_memory().percent)
        disk = float(psutil.disk_usage(self.disk_path).percent)
        uptime = int(max(0, time.time() - psutil.boot_time()))
        top_cpu, top_mem = _collect_top_processes()

        raw_payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": round(min(100.0, max(0.0, cpu)), 2),
            "ram_percent": round(min(100.0, max(0.0, ram)), 2),
            "disk_percent": round(min(100.0, max(0.0, disk)), 2),
            "net_bytes_sent": int(net.bytes_sent),
            "net_bytes_recv": int(net.bytes_recv),
            "net_sent_per_sec": round(sent_rate, 2),
            "net_recv_per_sec": round(recv_rate, 2),
            "uptime_seconds": uptime,
            "load_avg_1m": _read_load_avg_1m(),
            "temperature_c": _read_temperature_c(),
            "service_status": collect_service_status(self.services),
            "top_cpu_processes": top_cpu,
            "top_mem_processes": top_mem,
        }
        return redact_payload(raw_payload)


def load_credentials(token_file: Path) -> Optional[dict[str, str]]:
    if not token_file.exists():
        return None
    try:
        data = json.loads(token_file.read_text(encoding="utf-8"))
        if data.get("machine_id") and data.get("agent_token"):
            return data
    except Exception:
        return None
    return None


def save_credentials(token_file: Path, machine_id: str, agent_token: str) -> None:
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(
        json.dumps({"machine_id": machine_id, "agent_token": agent_token}, indent=2),
        encoding="utf-8",
    )
    try:
        os.chmod(token_file, 0o600)
    except OSError:
        pass


def build_egress_record(
    machine_id: str,
    endpoint: str,
    payload: dict[str, Any],
    http_status: int,
    egress_log_path: Path,
) -> dict[str, Any]:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "machine_id": machine_id,
        "endpoint": endpoint,
        "http_status": http_status,
        "fields_sent": sorted(payload.keys()),
        "process_count": len(payload.get("top_cpu_processes", [])) + len(payload.get("top_mem_processes", [])),
        "redacted_locally": True,
        "local_log_path": str(egress_log_path),
    }


def write_egress_log(egress_log_path: Path, record: dict[str, Any]) -> None:
    egress_log_path.parent.mkdir(parents=True, exist_ok=True)
    with egress_log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    try:
        os.chmod(egress_log_path, 0o600)
    except OSError:
        pass


def register_machine(
    client: httpx.Client,
    base_url: str,
    enrollment_key: str,
    host_machine_id: Optional[str],
) -> tuple[str, str]:
    hostname = redact_text(socket.gethostname(), max_len=128)
    body: dict[str, Any] = {
        "hostname": hostname,
        "os_name": _detect_os_name(),
        "platform": "linux",
        "data_source": "REAL",
    }
    if host_machine_id:
        body["host_machine_id"] = host_machine_id
    resp = client.post(
        f"{base_url}/api/v1/machines/register",
        json=body,
        headers={"X-Enrollment-Key": enrollment_key},
    )
    resp.raise_for_status()
    data = resp.json()
    return data["machine_id"], data["agent_token"]


def run_agent(args: argparse.Namespace) -> int:
    base_url = args.url.rstrip("/")
    token_file = Path(args.token_file)
    egress_log_path = Path(args.egress_log)
    services = [s.strip() for s in args.services.split(",") if s.strip()]
    running = True

    def _stop(_signum: int, _frame: Any) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    collector = MetricCollector(disk_path=args.disk_path, services=services)
    backoff = 1.0

    with httpx.Client(timeout=10.0) as client:
        creds = load_credentials(token_file)
        if creds is None:
            if not args.enrollment_key:
                print("ERROR: --enrollment-key or ENROLLMENT_KEY is required for initial registration.", file=sys.stderr)
                return 2
            machine_id, agent_token = register_machine(
                client, base_url, args.enrollment_key, args.host_machine_id
            )
            save_credentials(token_file, machine_id, agent_token)
            print(f"[ubuntu-agent] Registered as {machine_id} (credentials saved to {token_file})")
        else:
            machine_id = creds["machine_id"]
            agent_token = creds["agent_token"]
            print(f"[ubuntu-agent] Using existing registration {machine_id}")

        time.sleep(0.5)

        while running:
            payload = collector.collect()
            try:
                resp = client.post(
                    f"{base_url}/api/v1/metrics",
                    json=payload,
                    headers={"Authorization": f"Bearer {agent_token}"},
                )
                if resp.status_code == 401 and args.enrollment_key:
                    print("[ubuntu-agent] Token rejected (401); re-registering...")
                    machine_id, agent_token = register_machine(
                        client, base_url, args.enrollment_key, args.host_machine_id
                    )
                    save_credentials(token_file, machine_id, agent_token)
                    resp = client.post(
                        f"{base_url}/api/v1/metrics",
                        json=payload,
                        headers={"Authorization": f"Bearer {agent_token}"},
                    )
                resp.raise_for_status()
                backoff = 1.0

                egress_rec = build_egress_record(
                    machine_id, "/api/v1/metrics", payload, resp.status_code, egress_log_path
                )
                write_egress_log(egress_log_path, egress_rec)
                try:
                    client.post(
                        f"{base_url}/api/v1/egress",
                        json=egress_rec,
                        headers={"Authorization": f"Bearer {agent_token}"},
                    )
                except Exception:
                    pass

                print(
                    f"[ubuntu-agent] {machine_id} -> cpu={payload['cpu_percent']}% "
                    f"ram={payload['ram_percent']}% disk={payload['disk_percent']}% "
                    f"load1m={payload['load_avg_1m']}"
                )
            except Exception as exc:
                print(f"[ubuntu-agent] Post failed ({exc}); retrying in {backoff:.0f}s", file=sys.stderr)
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
                if args.once:
                    return 1
                continue

            if args.once:
                break
            time.sleep(args.interval)

    print("[ubuntu-agent] Stopped cleanly.")
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="OpsGenie-Lite Ubuntu monitoring agent")
    p.add_argument("--url", default=os.environ.get("OPSGENIE_URL", "http://192.168.56.1:8000"))
    p.add_argument("--enrollment-key", default=os.environ.get("ENROLLMENT_KEY", ""))
    p.add_argument("--interval", type=float, default=float(os.environ.get("AGENT_INTERVAL_SECONDS", "5")))
    p.add_argument("--disk-path", default=os.environ.get("AGENT_DISK_PATH", "/"))
    p.add_argument("--host-machine-id", default=os.environ.get("HOST_MACHINE_ID"))
    p.add_argument("--token-file", default=os.environ.get("AGENT_TOKEN_FILE", str(DEFAULT_TOKEN_FILE)))
    p.add_argument("--egress-log", default=os.environ.get("AGENT_EGRESS_LOG", str(DEFAULT_EGRESS_LOG)))
    p.add_argument("--services", default=os.environ.get("AGENT_SERVICES", ",".join(DEFAULT_SERVICES)))
    p.add_argument("--once", action="store_true", help="Send one metric sample and exit")
    return p.parse_args()


if __name__ == "__main__":
    raise SystemExit(run_agent(parse_args()))
