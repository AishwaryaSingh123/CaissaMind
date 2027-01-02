"""Wave 6 tests: Telegram, WhatsApp, Instagram, Discord Ed25519, guest opponents, daemon, voice."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from backend.database import redis_client
from backend.models.user import User
from backend.services.auth_service import create_token_pair, hash_password
from backend.services.job_queue import drain_inmemory_jobs
from backend.services.live_game_daemon import LiveGameCompanionDaemon


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    redis_client.reset_redis_client_for_tests(None)
    drain_inmemory_jobs()
    yield
    redis_client.reset_redis_client_for_tests(None)
    drain_inmemory_jobs()


def _meta_sig(raw: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def test_telegram_webhook_secret_and_guest_opponent_flow(client, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret-123")

    # Invalid secret -> 401
    assert client.post(
        "/comms/webhooks/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        json={"message": {"text": "/daily", "from": {"id": 111}}},
    ).status_code == 401

    hdrs = {"X-Telegram-Bot-Api-Secret-Token": "tg-secret-123"}
    # Unregistered opponent watches external Lichess game
    r_watch = client.post(
        "/comms/webhooks/telegram",
        headers=hdrs,
        json={"message": {"text": "/watch https://lichess.org/AbCdEfGh", "from": {"id": 999, "username": "guest_opp"}}},
    )
    assert r_watch.status_code == 200
    assert r_watch.json()["guestMode"] is True
    assert "fair-play mode" in r_watch.json()["reply"].lower()

    # Fair-play guard blocks mid-game engine review on active external online game
    r_rev = client.post(
        "/comms/webhooks/telegram",
        headers=hdrs,
        json={"message": {"text": "/review", "from": {"id": 999, "username": "guest_opp"}}},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["blockedByFairPlay"] is True

    # Guest can play casual SAN moves over chat without an account
    r_move = client.post(
        "/comms/webhooks/telegram",
        headers=hdrs,
        json={"message": {"text": "/move e4", "from": {"id": 555, "username": "casual_guest"}}},
    )
    assert r_move.status_code == 200
    assert "Played e4" in r_move.json()["reply"]


def test_whatsapp_and_instagram_hmac_verification(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_BOT_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_BOT_ENABLED", "true")
    monkeypatch.setenv("META_APP_SECRET", "meta-app-secret")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "wa-verify")
    monkeypatch.setenv("INSTAGRAM_VERIFY_TOKEN", "ig-verify")

    # Challenge verification
    assert client.get("/comms/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wa-verify&hub.challenge=42").text == "42"
    assert client.get("/comms/webhooks/instagram?hub.mode=subscribe&hub.verify_token=bad&hub.challenge=42").status_code == 403

    wa_raw = json.dumps({
        "entry": [{"changes": [{"value": {"contacts": [{"profile": {"name": "Sam"}}], "messages": [{"from": "15550001", "text": {"body": "/daily"}}]}}]}]
    }).encode("utf-8")
    assert client.post("/comms/webhooks/whatsapp", content=wa_raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    r_wa = client.post("/comms/webhooks/whatsapp", content=wa_raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": _meta_sig(wa_raw, "meta-app-secret")})
    assert r_wa.status_code == 200 and r_wa.json()["channel"] == "whatsapp"

    ig_raw = json.dumps({
        "entry": [{"messaging": [{"sender": {"id": "ig_user_77"}, "message": {"text": "/help"}}]}]
    }).encode("utf-8")
    r_ig = client.post("/comms/webhooks/instagram", content=ig_raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": _meta_sig(ig_raw, "meta-app-secret")})
    assert r_ig.status_code == 200 and r_ig.json()["channel"] == "instagram"


def test_discord_ed25519_verification_and_ping(client, monkeypatch):
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    monkeypatch.setenv("DISCORD_BOT_ENABLED", "true")
    monkeypatch.setenv("DISCORD_PUBLIC_KEY", pub_hex)

    ts = "1700000000"
    ping_raw = json.dumps({"type": 1}).encode("utf-8")
    sig = priv.sign(ts.encode("utf-8") + ping_raw).hex()

    # Bad signature -> 401
    assert client.post(
        "/comms/webhooks/discord",
        content=ping_raw,
        headers={"Content-Type": "application/json", "X-Signature-Ed25519": "00" * 64, "X-Signature-Timestamp": ts},
    ).status_code == 401

    # Valid PING -> {"type": 1}
    r_ping = client.post(
        "/comms/webhooks/discord",
        content=ping_raw,
        headers={"Content-Type": "application/json", "X-Signature-Ed25519": sig, "X-Signature-Timestamp": ts},
    )
    assert r_ping.status_code == 200 and r_ping.json() == {"type": 1}

    # Valid slash command
    cmd_raw = json.dumps({"type": 2, "data": {"name": "daily"}, "user": {"id": "d42", "username": "ext_disc"}}).encode("utf-8")
    cmd_sig = priv.sign(ts.encode("utf-8") + cmd_raw).hex()
    r_cmd = client.post(
        "/comms/webhooks/discord",
        content=cmd_raw,
        headers={"Content-Type": "application/json", "X-Signature-Ed25519": cmd_sig, "X-Signature-Timestamp": ts},
    )
    assert r_cmd.status_code == 200 and r_cmd.json()["type"] == 4


def test_live_companion_daemon_fair_play_and_post_game_queue():
    state = [
        {
            "sessionId": "lichess-ext-1",
            "platform": "lichess",
            "moves": ["e4"],
            "status": "active",
            "whiteClockMs": 22_000,
            "blackClockMs": 120_000,
            "channels": ["telegram", "discord", "whatsapp", "instagram"],
            "opponentRegistered": False,
        }
    ]
    daemon = LiveGameCompanionDaemon(lambda: state, poll_interval_seconds=0.5)
    ev1 = daemon.run_once()
    types1 = [e["type"] for e in ev1]
    assert "MOVE_SYNC" in types1
    assert "CLOCK_WARNING" in types1
    assert "POST_GAME_REVIEW_QUEUED" not in types1
    assert all(e.get("engineHintIncluded", False) is False for e in ev1)
    assert drain_inmemory_jobs() == []

    # Finish game -> automatically queues post-game analysis job (even for unregistered opponent!)
    state[0]["moves"] = ["e4", "e5"]
    state[0]["status"] = "finished"
    ev2 = daemon.run_once()
    assert any(e["type"] == "POST_GAME_REVIEW_QUEUED" for e in ev2)
    jobs = drain_inmemory_jobs()
    assert len(jobs) == 1 and jobs[0]["payload"]["opponentRegistered"] is False

    # Already-finished session is not re-queued
    assert daemon.run_once() == []


def test_voice_token_and_signal(client, db_session, monkeypatch):
    user = User(email="v@example.com", username="voice_u", hashed_password=hash_password("StrongTestPass!123"), is_active=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    headers = {"Authorization": f"Bearer {create_token_pair(user.id).access_token}"}

    # Disabled -> 503
    monkeypatch.setenv("VOICE_ENABLED", "false")
    assert client.post("/comms/voice/token", headers=headers, json={"roomId": "r1"}).status_code == 503

    # Enabled -> returns signed LiveKit JWT token
    monkeypatch.setenv("VOICE_ENABLED", "true")
    monkeypatch.setenv("LIVEKIT_API_KEY", "lk_test_key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "lk_test_secret_123456789")
    monkeypatch.setenv("LIVEKIT_URL", "wss://livekit.example.com")
    r_tok = client.post("/comms/voice/token", headers=headers, json={"roomId": "r1"})
    assert r_tok.status_code == 200 and r_tok.json()["roomId"] == "r1" and r_tok.json()["token"]

    # Signaling
    r_sig = client.post("/comms/voice/signal", headers=headers, json={"roomId": "r1", "type": "offer", "data": {"sdp": "v=0"}})
    assert r_sig.status_code == 200 and r_sig.json()["ok"] is True
    assert client.post("/comms/voice/signal", headers=headers, json={"roomId": "r1", "type": "bogus", "data": {}}).status_code == 422
