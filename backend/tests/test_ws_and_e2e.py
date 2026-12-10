import os
os.environ["OPSGENIE_NO_AUTOSTART"] = "1"
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.store import MemoryStore
from backend.main import create_app

S = Settings("development", "127.0.0.1", 8000, "memory", "", "", "dash-key", "enroll-key", "simulate", False, 14, 45, 120)
HDR = {"X-API-Key": "dash-key"}


@pytest.fixture()
def client():
    return TestClient(create_app(S, MemoryStore()))


def test_websocket_auth_and_e2e_flow(client):
    # Unauthenticated WS rejected
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/live?api_key=wrong"):
            pass

    # Authenticated WS connects and receives welcome frame
    with client.websocket_connect("/ws/live?api_key=dash-key") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["payload"]["operating_mode"] == "simulate"

    # Step simulator, inject fault, verify alerts + incident + evaluation APIs
    assert client.post("/api/v1/simulator/step", json={"steps": 22}, headers=HDR).status_code == 200
    assert client.post(
        "/api/v1/simulator/inject",
        json={"machine_id": "sim-db-01", "fault_type": "cpu_saturation", "intensity": 1.2},
        headers=HDR,
    ).status_code == 200
    assert client.post("/api/v1/simulator/step", json={"steps": 2}, headers=HDR).status_code == 200

    alerts = client.get("/api/v1/alerts?status=OPEN&data_source=SIMULATED", headers=HDR).json()
    assert alerts["count"] >= 1

    inc = client.post("/api/v1/incidents/analyze", json={"machine_id": "sim-db-01"}, headers=HDR).json()
    assert len(inc["reasoning_trace"]) == 7
    assert inc["grounding_verification"]["grounded"] is True

    ev = client.get("/api/v1/ml/evaluation", headers=HDR).json()
    assert ev["anomaly_detection"]["f1"] > 0.5
    assert "root_cause_and_grounding" in ev
    assert "abstention" in ev

    fc = client.get("/api/v1/machines/sim-db-01/forecast", headers=HDR).json()
    assert fc["ready"] is True

    res = client.get("/api/v1/machines/sim-db-01/research", headers=HDR).json()
    assert "drift" in res
