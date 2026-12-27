import base64
import json

import pytest
from fastapi.testclient import TestClient

from security.admin_panel import auth
from security.admin_panel.main import app
from security.anomaly.anomaly_logger import AnomalyLogger

PNG_SAMPLE = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d494844520000000100000001"
        "08060000001f15c4890000000b49444154789c636000020000"
        "050001a5f645400000000049454e44ae426082"
    )
).decode("ascii")


@pytest.fixture
def client(monkeypatch, tmp_path):
    original_whitelist = auth.IP_WHITELIST[:]
    if "testclient" not in auth.IP_WHITELIST:
        auth.IP_WHITELIST.append("testclient")
    database_path = tmp_path / "ticket-events.sqlite"
    monkeypatch.setenv("SECURITY_DB_PATH", str(database_path))
    token = auth.create_admin_token(auth.ADMIN_USERNAME)
    yield TestClient(app), {"Authorization": f"Bearer {token}"}, database_path
    auth.IP_WHITELIST[:] = original_whitelist


def test_ticket_encrypt_decrypt_image_and_operation_events(client):
    test_client, headers, database_path = client
    response = test_client.post(
        "/admin/tickets",
        headers=headers,
        json={
            "title": "Move submission issue",
            "description": "The captured move was not applied to the game.",
            "passphrase": "demo-passphrase-01",
            "image_b64": PNG_SAMPLE,
            "image_filename": "proof.png",
            "image_mime": "image/png",
        },
    )
    assert response.status_code == 201
    ticket = response.json()
    assert ticket["ticket_id"]
    assert ticket["ciphertext_b64"]
    assert ticket["content_sha256"]
    assert ticket["signature_b64"]
    assert ticket["metrics"]["encrypt_ms"] >= 0
    assert ticket["metrics"]["sign_ms"] >= 0
    assert "The captured move" not in json.dumps(ticket)

    retrieved = test_client.get(f"/admin/tickets/{ticket['ticket_id']}", headers=headers)
    assert retrieved.status_code == 200
    assert retrieved.json()["ciphertext_b64"] == ticket["ciphertext_b64"]
    assert retrieved.json()["image_attached"] is True
    assert "The captured move" not in json.dumps(retrieved.json())

    failed = test_client.post(
        f"/admin/tickets/{ticket['ticket_id']}/decrypt",
        headers=headers,
        json={"passphrase": "wrong-passphrase"},
    )
    assert failed.status_code == 422

    decrypted = test_client.post(
        f"/admin/tickets/{ticket['ticket_id']}/decrypt",
        headers=headers,
        json={"passphrase": "demo-passphrase-01"},
    )
    assert decrypted.status_code == 200
    content = decrypted.json()
    assert content["description"] == "The captured move was not applied to the game."
    assert content["image_b64"] == PNG_SAMPLE
    assert content["image_filename"] == "proof.png"
    assert content["performance"]["decrypt_ms"] >= 0
    assert content["performance"]["signature_verify_ms"] >= 0

    events = AnomalyLogger(str(database_path)).get_recent_events(limit=20)
    event_types = {event["event_type"] for event in events}
    assert {
        "TICKET_ENCRYPTED",
        "TICKET_HASHED",
        "TICKET_SIGNED",
        "TICKET_SIGNATURE_VERIFIED",
        "TICKET_DECRYPTED",
        "TICKET_DECRYPTION_FAILED",
    }.issubset(event_types)
    assert all("operation_ms" in event["details"] for event in events)
    assert all("The captured move" not in json.dumps(event) for event in events)


def test_ticket_rejects_unsupported_image_type(client):
    test_client, headers, _ = client
    response = test_client.post(
        "/admin/tickets",
        headers=headers,
        json={
            "title": "Unsupported proof",
            "description": "Test attachment validation.",
            "passphrase": "demo-passphrase-01",
            "image_b64": base64.b64encode(b"proof").decode("ascii"),
            "image_filename": "proof.svg",
            "image_mime": "image/svg+xml",
        },
    )
    assert response.status_code == 422
