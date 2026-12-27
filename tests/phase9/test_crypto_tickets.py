import base64
import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, configure_sqlite_for_tests, get_db
from backend.main import create_app
from backend.models.user import User
from backend.services.auth_service import create_access_token, hash_password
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
    key_path = tmp_path / "support_ticket_master.key"
    monkeypatch.setenv("SECURITY_DB_PATH", str(database_path))
    monkeypatch.setenv("SECURITY_TICKETS_DB_PATH", str(database_path))
    monkeypatch.setenv("SUPPORT_TICKET_KEY_PATH", str(key_path))
    monkeypatch.delenv("SUPPORT_TICKET_MASTER_KEY", raising=False)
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
            "image_b64": PNG_SAMPLE,
            "image_filename": "proof.png",
            "image_mime": "image/png",
        },
    )
    assert response.status_code == 201
    ticket = response.json()
    ticket_id = ticket["ticket_id"]
    assert ticket_id
    assert ticket["ciphertext_b64"]
    assert ticket["content_sha256"]
    assert ticket["signature_b64"]
    assert ticket["metrics"]["encrypt_ms"] >= 0
    assert ticket["metrics"]["sign_ms"] >= 0
    assert "The captured move" not in json.dumps(ticket)

    retrieved = test_client.get(f"/admin/tickets/{ticket_id}", headers=headers)
    assert retrieved.status_code == 200
    assert retrieved.json()["ciphertext_b64"] == ticket["ciphertext_b64"]
    assert retrieved.json()["image_attached"] is True
    assert "The captured move" not in json.dumps(retrieved.json())

    # Unauthorized decryption must be rejected (missing bearer token -> 401)
    unauth = test_client.post(f"/admin/tickets/{ticket_id}/decrypt")
    assert unauth.status_code == 401

    # Authorized admin decryption succeeds
    decrypted = test_client.post(f"/admin/tickets/{ticket_id}/decrypt", headers=headers)
    assert decrypted.status_code == 200
    content = decrypted.json()
    assert content["description"] == "The captured move was not applied to the game."
    assert content["image_b64"] == PNG_SAMPLE
    assert content["image_filename"] == "proof.png"
    assert content["performance"]["decrypt_ms"] >= 0
    assert content["performance"]["signature_verify_ms"] >= 0

    # Tampered ciphertext must fail with 422 and log TICKET_DECRYPTION_FAILED
    with closing(sqlite3.connect(database_path)) as conn:
        row = conn.execute(
            "SELECT ciphertext FROM encrypted_support_tickets WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        tampered = bytearray(row[0])
        tampered[0] ^= 0xFF
        conn.execute(
            "UPDATE encrypted_support_tickets SET ciphertext = ? WHERE ticket_id = ?",
            (bytes(tampered), ticket_id),
        )
        conn.commit()

    failed = test_client.post(f"/admin/tickets/{ticket_id}/decrypt", headers=headers)
    assert failed.status_code == 422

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


def test_legacy_ticket_without_wrapped_key_fails_clearly(client):
    test_client, headers, database_path = client
    created = test_client.post(
        "/admin/tickets",
        headers=headers,
        json={"title": "Legacy format ticket", "description": "Old ticket format."},
    )
    assert created.status_code == 201
    ticket_id = created.json()["ticket_id"]

    with closing(sqlite3.connect(database_path)) as conn:
        conn.execute(
            "UPDATE encrypted_support_tickets SET wrapped_key = NULL WHERE ticket_id = ?",
            (ticket_id,),
        )
        conn.commit()

    response = test_client.post(f"/admin/tickets/{ticket_id}/decrypt", headers=headers)
    assert response.status_code == 409
    assert "legacy" in response.json()["detail"].lower()


def test_admin_decrypt_rejects_non_whitelisted_ip(client):
    test_client, headers, _ = client
    original = auth.IP_WHITELIST[:]
    auth.IP_WHITELIST[:] = ["127.0.0.1"]
    try:
        response = test_client.post(f"/admin/tickets/{uuid4()}/decrypt", headers=headers)
        assert response.status_code == 403
    finally:
        auth.IP_WHITELIST[:] = original


def test_user_cannot_read_another_users_support_ticket(monkeypatch, tmp_path):
    database_path = tmp_path / "support-isolation.sqlite"
    key_path = tmp_path / "support_ticket_master.key"
    monkeypatch.setenv("SECURITY_DB_PATH", str(database_path))
    monkeypatch.setenv("SECURITY_TICKETS_DB_PATH", str(database_path))
    monkeypatch.setenv("SUPPORT_TICKET_KEY_PATH", str(key_path))
    monkeypatch.delenv("SUPPORT_TICKET_MASTER_KEY", raising=False)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    configure_sqlite_for_tests(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        alice = User(email="alice_t@example.com", username="alice_t", hashed_password=hash_password("pw123456"), is_active=True)
        bob = User(email="bob_t@example.com", username="bob_t", hashed_password=hash_password("pw123456"), is_active=True)
        db.add_all([alice, bob])
        db.commit()
        db.refresh(alice)
        db.refresh(bob)
        token_a = create_access_token(alice.id)
        token_b = create_access_token(bob.id)

        backend_app = create_app()
        backend_app.dependency_overrides[get_db] = lambda: db
        api_client = TestClient(backend_app)

        created = api_client.post(
            "/support/tickets",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"title": "Alice private ticket", "description": "Private details for Alice."},
        )
        assert created.status_code == 201
        ticket_id = created.json()["ticket_id"]

        own_read = api_client.get(
            f"/support/tickets/{ticket_id}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert own_read.status_code == 200
        assert own_read.json()["description"] == "Private details for Alice."

        other_read = api_client.get(
            f"/support/tickets/{ticket_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert other_read.status_code == 404
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def test_ticket_rejects_unsupported_image_type(client):
    test_client, headers, _ = client
    response = test_client.post(
        "/admin/tickets",
        headers=headers,
        json={
            "title": "Unsupported proof",
            "description": "Test attachment validation.",
            "image_b64": base64.b64encode(b"proof").decode("ascii"),
            "image_filename": "proof.svg",
            "image_mime": "image/svg+xml",
        },
    )
    assert response.status_code == 422
