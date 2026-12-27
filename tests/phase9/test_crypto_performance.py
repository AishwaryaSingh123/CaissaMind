import json
from uuid import uuid4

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
    db_path = tmp_path / "events.sqlite"
    key_path = tmp_path / "support_ticket_master.key"
    monkeypatch.setenv("SECURITY_DB_PATH", str(db_path))
    monkeypatch.setenv("SECURITY_TICKETS_DB_PATH", str(db_path))
    monkeypatch.setenv("SUPPORT_TICKET_KEY_PATH", str(key_path))
    monkeypatch.delenv("SUPPORT_TICKET_MASTER_KEY", raising=False)
    yield TestClient(app)
    auth.IP_WHITELIST[:] = original_whitelist


@pytest.fixture
def admin_headers():
    token = auth.create_admin_token(auth.ADMIN_USERNAME)
    return {"Authorization": f"Bearer {token}"}


def test_crypto_performance_requires_admin_auth(client):
    response = client.post(
        "/admin/crypto/performance",
        json={"ticket_id": str(uuid4())},
    )
    assert response.status_code == 401


def test_crypto_performance_report_is_measured_and_persisted(client, admin_headers, tmp_path):
    created = client.post(
        "/admin/tickets",
        headers=admin_headers,
        json={
            "title": "Benchmark ticket",
            "description": '[Event "Test"]\n1. e4 e5 *',
        },
    )
    assert created.status_code == 201
    ticket_id = created.json()["ticket_id"]

    response = client.post(
        "/admin/crypto/performance",
        headers=admin_headers,
        json={"ticket_id": ticket_id},
    )
    assert response.status_code == 200
    report = response.json()["report"]
    assert report["algorithms"] == {
        "encryption": "AES-256-GCM",
        "hash": "SHA-256",
        "signature": "ECDSA P-256 / SHA-256",
    }
    assert report["sample_bytes"] > 0
    assert report["ticket_id"] == ticket_id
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
    events = AnomalyLogger(str(tmp_path / "events.sqlite")).get_recent_events(limit=20)
    performance_event = next(event for event in events if event["event_type"] == "CRYPTO_PERFORMANCE_REPORT")
    assert performance_event["details"]["ticket_id"] == ticket_id
    assert {item["operation"] for item in performance_event["details"]["operations"]} == {
        "encrypt",
        "decrypt",
        "hash",
        "sign",
        "verify_signature",
    }


def test_crypto_performance_rejects_invalid_and_missing_ticket_id(client, admin_headers):
    malformed = client.post(
        "/admin/crypto/performance",
        headers=admin_headers,
        json={"ticket_id": "short-id"},
    )
    assert malformed.status_code == 422

    missing = client.post(
        "/admin/crypto/performance",
        headers=admin_headers,
        json={"ticket_id": str(uuid4())},
    )
    assert missing.status_code == 404
