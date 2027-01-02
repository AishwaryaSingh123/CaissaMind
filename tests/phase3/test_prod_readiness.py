"""Production-readiness tests: Redis limiter URI, Pub/Sub echo filter, outbound senders, public fetchers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.limiter import get_limiter_storage_uri
from backend.routers.rooms import INSTANCE_ID, should_process_pubsub_event
from backend.services.live_game_daemon import (
    fetch_chesscom_public_current_games,
    fetch_lichess_public_game,
)
from backend.services.omnichannel_senders import dispatch_notification


def test_limiter_uses_redis_when_configured(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert get_limiter_storage_uri() == "memory://"
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    fake_client = MagicMock()
    with patch("redis.Redis.from_url", return_value=fake_client):
        assert get_limiter_storage_uri() == "redis://redis:6379/0"
    fake_client.ping.side_effect = ConnectionError("down")
    with patch("redis.Redis.from_url", return_value=fake_client):
        assert get_limiter_storage_uri() == "memory://"


def test_pubsub_skips_same_instance_echo():
    assert should_process_pubsub_event({"originInstance": INSTANCE_ID}) is False
    assert should_process_pubsub_event({"originInstance": "other-pod"}) is True
    assert should_process_pubsub_event({}) is True


def test_outbound_senders_noop_when_unconfigured_and_send_when_configured(monkeypatch):
    for var in (
        "TELEGRAM_BOT_TOKEN",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "INSTAGRAM_ACCESS_TOKEN",
        "DISCORD_BOT_TOKEN",
        "DISCORD_WEBHOOK_URL",
    ):
        monkeypatch.delenv(var, raising=False)

    for ch in ("telegram", "whatsapp", "instagram", "discord"):
        res = dispatch_notification(ch, "123", "Move synced: e4")
        assert res["sent"] is False and res["reason"] == "unconfigured"

    fake_resp = MagicMock(status_code=200)
    fake_resp.raise_for_status = MagicMock()
    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.post.return_value = fake_resp

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake-tg-token")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "fake-wa-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "999")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "fake-ig-token")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/hook")

    with patch("backend.services.omnichannel_senders.httpx.Client", return_value=fake_client):
        assert dispatch_notification("telegram", "42", "hi")["sent"] is True
        assert dispatch_notification("whatsapp", "15551234", "hi")["sent"] is True
        assert dispatch_notification("instagram", "ig1", "hi")["sent"] is True
        assert dispatch_notification("discord", "ch1", "hi")["sent"] is True
        assert fake_client.post.call_count == 4


def test_public_game_fetchers_parse_official_api_json():
    lichess_resp = MagicMock(status_code=200)
    lichess_resp.raise_for_status = MagicMock()
    lichess_resp.json.return_value = {"moves": "e4 e5 Nf3", "status": "started"}

    cc_resp = MagicMock(status_code=200)
    cc_resp.raise_for_status = MagicMock()
    cc_resp.json.return_value = {"games": [{"url": "https://www.chess.com/game/daily/98765"}]}

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.get.side_effect = [lichess_resp, cc_resp]

    with patch("httpx.Client", return_value=fake_client):
        lg = fetch_lichess_public_game("AbCd1234")
        assert lg is not None and lg["moves"] == ["e4", "e5", "Nf3"] and lg["status"] == "active"
        cc = fetch_chesscom_public_current_games("hikaru")
        assert len(cc) == 1 and cc[0]["sessionId"] == "chesscom:98765"


def test_alembic_and_tls_overlay_files_exist():
    assert Path("alembic.ini").is_file()
    assert Path("alembic/env.py").is_file()
    assert Path("alembic/versions/0001_initial_schema.py").is_file()
    assert Path("Caddyfile").is_file()
    assert Path("docker-compose.prod.yml").is_file()
