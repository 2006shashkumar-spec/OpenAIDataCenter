"""Pydantic schemas: validated API inputs/outputs. Every metric and machine
carries an explicit data_source so REAL and SIMULATED data are never mixed."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

DataSource = Literal["REAL", "SIMULATED"]


class MachineRegister(BaseModel):
    hostname: str = Field(min_length=1, max_length=128)
    os_name: str = Field(min_length=1, max_length=128)
    platform: Literal["windows", "linux", "simulated"]
    data_source: DataSource = "REAL"
    # A VirtualBox guest shares the host's physical hardware. Set this to the
    # host's machine_id so the two are never counted as independent servers.
    host_machine_id: Optional[str] = None


class MachineRegistered(BaseModel):
    machine_id: str
    agent_token: str  # shown ONCE; only its SHA-256 hash is stored
    note: str = "Store this token securely. It cannot be retrieved again."


class ProcessInfo(BaseModel):
    name: str = Field(max_length=128)
    pid: int
    cpu_percent: float = Field(ge=0)
    memory_percent: float = Field(ge=0)


class ServiceStatusInfo(BaseModel):
    name: str = Field(max_length=64)
    status: Literal["active", "inactive", "unavailable"]


class MetricSample(BaseModel):
    timestamp: Optional[datetime] = None  # server time is used if omitted
    cpu_percent: float = Field(ge=0, le=100)
    ram_percent: float = Field(ge=0, le=100)
    disk_percent: float = Field(ge=0, le=100)
    net_bytes_sent: int = Field(ge=0)
    net_bytes_recv: int = Field(ge=0)
    net_sent_per_sec: Optional[float] = Field(default=None, ge=0)
    net_recv_per_sec: Optional[float] = Field(default=None, ge=0)
    uptime_seconds: Optional[int] = Field(default=None, ge=0)
    load_avg_1m: Optional[float] = Field(default=None, ge=0)
    # None means "Sensor unavailable". Never fabricate a temperature.
    temperature_c: Optional[float] = None
    service_status: list[ServiceStatusInfo] = Field(default_factory=list, max_length=20)
    top_cpu_processes: list[ProcessInfo] = Field(default_factory=list, max_length=10)
    top_mem_processes: list[ProcessInfo] = Field(default_factory=list, max_length=10)


class EgressAuditEntry(BaseModel):
    timestamp: Optional[datetime] = None
    machine_id: str = Field(max_length=64)
    endpoint: str = Field(max_length=128)
    http_status: int = Field(ge=100, le=599)
    fields_sent: list[str] = Field(default_factory=list, max_length=40)
    process_count: int = Field(ge=0)
    redacted_locally: bool = True
    local_log_path: Optional[str] = Field(default=None, max_length=256)


class HealthReport(BaseModel):
    machine_id: str
    hostname: str
    platform: str
    data_source: DataSource
    status: Literal["HEALTHY", "WARNING", "CRITICAL", "OFFLINE", "NO_DATA"]
    score: Optional[int]
    reasons: list[str]
    last_seen: Optional[datetime]
    latest: Optional[dict]
    temperature: str
    shares_resources_with: Optional[str] = None


class IncidentAnalyzeRequest(BaseModel):
    machine_id: str = Field(min_length=1, max_length=64)
    alert_id: Optional[str] = None


class RemediationApproveRequest(BaseModel):
    action_id: Optional[str] = None
    approved_by: str = Field(default="operator", min_length=1, max_length=64)


class SimulatorStepRequest(BaseModel):
    steps: int = Field(default=1, ge=1, le=100)


class SimulatorStartRequest(BaseModel):
    interval_seconds: float = Field(default=3.0, ge=1.0, le=60.0)


class FaultInjectRequest(BaseModel):
    machine_id: str = Field(min_length=1, max_length=64)
    fault_type: str = Field(min_length=1, max_length=64)
    intensity: float = Field(default=1.0, ge=0.3, le=2.0)


class SimulatorRemediateRequest(BaseModel):
    machine_id: str = Field(min_length=1, max_length=64)
    action_id: str = Field(min_length=1, max_length=64)
    human_approved: bool = False
