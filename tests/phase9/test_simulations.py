import base64

import pytest
from fastapi.testclient import TestClient

from security.admin_panel import auth
from security.admin_panel.main import app
from security.anomaly.anomaly_logger import AnomalyLogger


@pytest.fixture
def client(monkeypatch, tmp_path):
    original_whitelist = auth.IP_WHITELIST[:]
    if "testclient" not in auth.IP_WHITELIST:
        auth.IP_WHITELIST.append("testclient")
    database_path = tmp_path / "simulation-events.sqlite"
    monkeypatch.setenv("SECURITY_DB_PATH", str(database_path))
    token = auth.create_admin_token(auth.ADMIN_USERNAME)
    yield TestClient(app), {"Authorization": f"Bearer {token}"}, database_path
    auth.IP_WHITELIST[:] = original_whitelist


def test_actual_and_broken_game_simulations_generate_offline_pcap(client):
    test_client, headers, database_path = client
    actual = test_client.post(
        "/admin/simulations/run",
        headers=headers,
        json={"scenario": "actual_game", "moves": "e4 e5 Nf3 Nc6"},
    )
    assert actual.status_code == 200
    actual_data = actual.json()
    assert actual_data["packets_generated"] == 4
    assert actual_data["simulated_only"] is True
    assert base64.b64decode(actual_data["pcap_b64"]).startswith(bytes.fromhex("d4c3b2a1"))

    broken = test_client.post(
        "/admin/simulations/run",
        headers=headers,
        json={"scenario": "broken_game", "moves": "e4 e5 e2e5"},
    )
    assert broken.status_code == 200
    broken_data = broken.json()
    assert broken_data["invalid_move"] == "e2e5"
    assert broken_data["packets_generated"] == 3

    events = AnomalyLogger(str(database_path)).get_recent_events(limit=20)
    event_types = {event["event_type"] for event in events}
    assert "SECURITY_SIMULATION_RUN" in event_types
    assert "INVALID_CHESS_MOVE_BLOCKED" in event_types
    assert all(event["details"].get("simulated_only", True) for event in events)


@pytest.mark.parametrize(
    "scenario",
    ["replay_attack", "brute_force", "port_scan", "benign_traffic"],
)
def test_security_simulations_support_existing_packet_scenarios(client, scenario):
    test_client, headers, _ = client
    response = test_client.post(
        "/admin/simulations/run",
        headers=headers,
        json={"scenario": scenario},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["scenario"] == scenario
    assert data["packets_generated"] > 0
    assert data["operation_ms"] >= 0
