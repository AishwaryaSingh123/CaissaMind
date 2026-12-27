import json

import pytest
from fastapi.testclient import TestClient

from security.admin_panel import auth
from security.admin_panel.main import app
from security.anomaly.anomaly_logger import AnomalyLogger


@pytest.fixture
def client(monkeypatch, tmp_path):
    original_whitelist = auth.IP_WHITELIST[:]
    auth.IP_WHITELIST.append("testclient")
    monkeypatch.setenv("SECURITY_DB_PATH", str(tmp_path / "events.sqlite"))
    yield TestClient(app)
    auth.IP_WHITELIST[:] = original_whitelist


@pytest.fixture
def admin_headers():
    token = auth.create_admin_token(auth.ADMIN_USERNAME)
    return {"Authorization": f"Bearer {token}"}


def test_crypto_performance_requires_admin_auth(client):
    response = client.post(
        "/admin/crypto/performance",
        json={"sample": "1. e4 e5"},
    )
    assert response.status_code == 401


def test_crypto_performance_report_is_measured_and_persisted(client, admin_headers, tmp_path):
    response = client.post(
        "/admin/crypto/performance",
        headers=admin_headers,
        json={"sample": '[Event "Test"]\n1. e4 e5 *', "ticket_id": "ticket-123"},
    )
    assert response.status_code == 200
    report = response.json()["report"]
    assert report["algorithms"] == {
        "encryption": "AES-256-GCM",
        "hash": "SHA-256",
        "signature": "ECDSA P-256 / SHA-256",
    }
    assert report["sample_bytes"] > 0
    assert report["ticket_id"] == "ticket-123"
    assert report["results"]
    for row in report["results"]:
        assert row["samples"] == 15
        assert row["encrypt_ms"] >= 0
        assert row["decrypt_ms"] >= 0
        assert row["hash_ms"] >= 0
        assert row["sign_ms"] >= 0
        assert row["verify_ms"] >= 0

    saved = client.get("/admin/crypto/performance?limit=1", headers=admin_headers)
    assert saved.status_code == 200
    assert saved.json()["reports"][0]["report_id"] == report["report_id"]
    assert "1. e4 e5" not in json.dumps(saved.json())
    events = AnomalyLogger(str(tmp_path / "events.sqlite")).get_recent_events(limit=10)
    performance_event = next(event for event in events if event["event_type"] == "CRYPTO_PERFORMANCE_REPORT")
    assert performance_event["details"]["ticket_id"] == "ticket-123"
    assert {item["operation"] for item in performance_event["details"]["operations"]} == {
        "encrypt",
        "decrypt",
        "hash",
        "sign",
        "verify_signature",
    }


def test_crypto_performance_rejects_empty_sample(client, admin_headers):
    response = client.post(
        "/admin/crypto/performance",
        headers=admin_headers,
        json={"sample": ""},
    )
    assert response.status_code == 422
