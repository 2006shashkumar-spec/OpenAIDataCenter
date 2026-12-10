import importlib.util
from datetime import timedelta
from pathlib import Path

from backend.config import Settings
from backend.database.store import MemoryStore, utcnow
from backend.ml.anomaly import PerMachineAnomalyDetector
from backend.ml.evaluation import run_honest_evaluation
from backend.security.safety import SafetyEngine
from backend.services.alerts import AlertService
from backend.services.contention import analyze_host_guest_contention
from backend.services.evidence_verifier import filter_ungrounded_hypotheses, verify_incident_grounding
from backend.services.ingestion import process_metric_sample
from backend.services.recovery_control import evaluate_recovery_attribution
from backend.simulation.calibration import get_calibration_summary, record_action_calibration
from backend.simulation.cut_point import compute_failure_chain_cut_point
from backend.simulation.datacenter import ActiveFault, SIM_TOPOLOGY

ROOT = Path(__file__).resolve().parents[2]


def test_evidence_grounding_verifier_catches_uncited_and_unresolvable():
    store = MemoryStore()
    store.register_evidence("ev-real-1", {"kind": "metric", "machine_id": "m1"})

    good_inc = {
        "hypotheses": [{"cause": "CPU spike", "cited_evidence_ids": ["ev-real-1"]}],
        "reasoning_trace": [{"agent": "monitoring", "status": "completed", "cited_evidence_ids": ["ev-real-1"]}],
    }
    res_good = verify_incident_grounding(store, good_inc)
    assert res_good["grounded"] is True
    assert res_good["hallucinated_evidence_rate"] == 0.0

    bad_inc = {
        "hypotheses": [
            {"cause": "Uncited claim", "cited_evidence_ids": []},
            {"cause": "Hallucinated ID", "cited_evidence_ids": ["ev-fake-999"]},
        ],
        "reasoning_trace": [{"agent": "root_cause", "status": "completed", "cited_evidence_ids": ["ev-real-1"]}],
    }
    res_bad = verify_incident_grounding(store, bad_inc)
    assert res_bad["grounded"] is False
    assert len(res_bad["uncited_claims"]) == 1
    assert "ev-fake-999" in res_bad["unresolvable_ids"]
    assert res_bad["hallucinated_evidence_rate"] > 0.0
    assert filter_ungrounded_hypotheses(store, bad_inc["hypotheses"]) == []


def test_self_resolution_control_attribution():
    # 1. Attributable to action: pre-trend flat/high at 90%, post drops to 25%
    pre_high = [{"cpu_percent": 88.0 + (i % 3)} for i in range(10)]
    post_recovered = [{"cpu_percent": 26.0}, {"cpu_percent": 24.0}, {"cpu_percent": 25.0}]
    res_action = evaluate_recovery_attribution(pre_high, post_recovered, "cpu_percent")
    assert res_action["attribution"] == "ATTRIBUTABLE_TO_ACTION"
    assert res_action["delta_vs_no_action"] >= 10.0

    # 2. Natural decay: pre-trend already dropping steadily 90 -> 45, post continues 40 -> 30
    pre_decay = [{"cpu_percent": 90.0 - i * 5.0} for i in range(10)]
    post_decay = [{"cpu_percent": 40.0}, {"cpu_percent": 35.0}, {"cpu_percent": 30.0}]
    res_decay = evaluate_recovery_attribution(pre_decay, post_decay, "cpu_percent")
    assert res_decay["attribution"] == "NATURAL_DECAY"

    # 3. Undetermined when insufficient history
    res_short = evaluate_recovery_attribution([{"cpu_percent": 90.0}], [{"cpu_percent": 20.0}], "cpu_percent")
    assert res_short["attribution"] == "UNDETERMINED"


def test_host_guest_contention_attribution():
    store = MemoryStore()
    det = PerMachineAnomalyDetector(min_samples=20)
    alerts = AlertService()
    host = {"machine_id": "m-win", "hostname": "win-host", "os_name": "Windows 11", "platform": "windows", "data_source": "REAL", "host_machine_id": None, "token_hash": "h1", "last_seen": utcnow()}
    vm = {"machine_id": "m-vm", "hostname": "ubuntu-vm", "os_name": "Ubuntu 24", "platform": "linux", "data_source": "REAL", "host_machine_id": "m-win", "token_hash": "h2", "last_seen": utcnow()}
    store.create_machine(host)
    store.create_machine(vm)

    t0 = utcnow()
    for i in range(4):
        ts = t0 - timedelta(seconds=5 * (4 - i))
        process_metric_sample(
            store, det, alerts, host,
            {"cpu_percent": 82.0 + i * 2, "ram_percent": 75.0, "disk_percent": 50.0, "net_bytes_sent": 100, "net_bytes_recv": 200,
             "top_cpu_processes": [{"name": "VirtualBoxVM.exe", "pid": 777, "cpu_percent": 65.0, "memory_percent": 15.0}]},
            now=ts,
        )
        process_metric_sample(
            store, det, alerts, vm,
            {"cpu_percent": 78.0 + i * 3, "ram_percent": 72.0, "disk_percent": 40.0, "net_bytes_sent": 100, "net_bytes_recv": 200},
            now=ts,
        )

    cont = analyze_host_guest_contention(store, "m-vm")
    assert cont["contention_detected"] is True
    assert "shares the physical hardware" in cont["disclosure"]
    assert len(cont["noisy_neighbour_processes"]) >= 1


def test_calibration_ledger_and_failure_chain_cut_point():
    store = MemoryStore()
    # High prediction error keeps risk budget tightened to LOW and lowers trust
    record_action_calibration(store, "throttle_batch_job", "sim-db-01", 90.0, 88.0, "cpu_percent")  # delta -2 vs predicted -42 -> err 40
    record_action_calibration(store, "throttle_batch_job", "sim-db-01", 88.0, 85.0, "cpu_percent")
    cal = get_calibration_summary(store)
    assert cal["overall_mae"] >= 30.0
    assert cal["tightened_risk_budget"] == "LOW"
    assert cal["safety_override_allowed"] is False

    # Safety engine never lets anything override REAL remediation lock
    safety = SafetyEngine()
    real_m = {"machine_id": "m-r", "hostname": "prod", "data_source": "REAL"}
    s_sim = Settings("development", "127.0.0.1", 8000, "memory", "", "", "d", "e", "simulate", False, 14, 45, 120)
    assert safety.evaluate(s_sim, store, real_m, "clear_temp_cache", human_approved=True).allowed_to_execute is False

    # Failure-chain cut point picks sim-db-01 when cascading_db_slowdown is active
    cp = compute_failure_chain_cut_point(
        SIM_TOPOLOGY,
        {"sim-db-01": ActiveFault("cascading_db_slowdown", "sim-db-01", 1.0)},
    )
    assert cp["has_active_cascade"] is True
    assert cp["recommended_node"] == "sim-db-01"
    assert "sim-api-01" in cp["nodes_protected"]
    assert "sim-web-01" in cp["nodes_protected"]


def test_agent_egress_record_and_ubuntu_service_status(tmp_path):
    spec = importlib.util.spec_from_file_location("win_agent", ROOT / "monitoring-agents/windows-agent/agent.py")
    mod = importlib.util.module_from_spec(spec)
    # Add windows-agent folder so `from redactor import ...` works cleanly
    import sys
    sys.path.insert(0, str(ROOT / "monitoring-agents/windows-agent"))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)

    log_file = tmp_path / "egress.jsonl"
    rec = mod.build_egress_record("m-1", "/api/v1/metrics", {"cpu_percent": 12.0, "top_cpu_processes": []}, 202, log_file)
    mod.write_egress_log(log_file, rec)
    assert log_file.exists()
    assert rec["redacted_locally"] is True
    assert "cpu_percent" in rec["fields_sent"]


def test_evaluation_includes_all_addendum_d_metrics():
    rep = run_honest_evaluation(seed=42)
    assert rep["threshold_only_baseline"]["false_positive_rate"] >= 0.0
    rca = rep["root_cause_and_grounding"]
    assert rca["root_cause_top1_accuracy"] >= 0.6
    assert rca["root_cause_top3_accuracy"] >= rca["root_cause_top1_accuracy"]
    assert rca["hallucinated_evidence_rate"] == 0.0
    assert rca["adversarial_unresolvable_caught"] is True
    assert rca["simulator_prediction_error_mae"] is not None
    assert rep["abstention"]["abstention_correctness"] == 1.0
