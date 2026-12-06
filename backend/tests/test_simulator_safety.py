from backend.config import Settings
from backend.database.store import MemoryStore
from backend.ml.anomaly import PerMachineAnomalyDetector
from backend.security.safety import SafetyEngine
from backend.services.alerts import AlertService
from backend.simulation.datacenter import DataCenterSimulator


def _settings(mode="observe", real_enabled=False):
    return Settings("development", "127.0.0.1", 8000, "memory", "", "", "dash", "enroll", mode, real_enabled, 14, 45, 120)


def test_simulator_tags_simulated_and_cascades_faults():
    store = MemoryStore()
    det = PerMachineAnomalyDetector(min_samples=20)
    alerts = AlertService()
    sim = DataCenterSimulator(seed=7)

    # Warmup 20 ticks
    sim.step(store, det, alerts, steps=20)
    machines = store.list_machines()
    assert len(machines) == 5
    assert all(m["data_source"] == "SIMULATED" for m in machines)

    # Inject cascading DB slowdown
    sim.inject_fault("sim-db-01", "cascading_db_slowdown", intensity=1.2)
    res = sim.step(store, det, alerts, steps=2)
    assert res["alerts_triggered"] >= 1
    db_latest = store.latest_metric("sim-db-01")
    api_latest = store.latest_metric("sim-api-01")
    assert db_latest["cpu_percent"] >= 80.0
    assert api_latest["cpu_percent"] >= 60.0  # downstream cascade impact


def test_safety_engine_blocks_real_and_gates_simulated():
    store = MemoryStore()
    det = PerMachineAnomalyDetector(min_samples=20)
    alerts = AlertService()
    safety = SafetyEngine()
    sim = DataCenterSimulator(seed=7)
    sim.step(store, det, alerts, steps=5)
    sim.inject_fault("sim-db-01", "cpu_saturation", intensity=1.0)

    # 1. observe mode blocks simulated execution
    res_obs = sim.apply_remediation("sim-db-01", "throttle_batch_job", _settings("observe", False), store, safety, human_approved=True)
    assert res_obs["executed"] is False
    assert res_obs["safety_decision"]["execution_mode"] == "DRY_RUN_ONLY"

    # 2. simulate mode allows SIMULATED execution and clears fault
    res_sim = sim.apply_remediation("sim-db-01", "throttle_batch_job", _settings("simulate", False), store, safety, human_approved=True)
    assert res_sim["executed"] is True
    assert res_sim["fault_cleared"] is True

    # 3. simulate mode STILL blocks REAL machine execution
    real_m = {"machine_id": "m-real", "hostname": "prod-win", "os_name": "Windows 11", "platform": "windows", "data_source": "REAL", "token_hash": "x"}
    store.create_machine(real_m)
    dec_real_blocked = safety.evaluate(_settings("simulate", False), store, real_m, "throttle_batch_job", human_approved=True)
    assert dec_real_blocked.allowed_to_execute is False
    assert dec_real_blocked.execution_mode == "BLOCKED"

    # 4. controlled + real_remediation_enabled + human_approved allows allowlisted action
    dec_real_ok = safety.evaluate(_settings("controlled", True), store, real_m, "throttle_batch_job", human_approved=True)
    assert dec_real_ok.allowed_to_execute is True
    assert dec_real_ok.execution_mode == "CONTROLLED_REAL_EXECUTION"

    # 5. Unknown action never allowed
    dec_unknown = safety.evaluate(_settings("controlled", True), store, real_m, "rm_rf_root", human_approved=True)
    assert dec_unknown.allowed_to_execute is False
