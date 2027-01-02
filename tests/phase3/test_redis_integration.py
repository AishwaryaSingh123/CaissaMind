"""Live Redis integration tests for Wave 1 (run by ci-wave1.yml service container)."""

from __future__ import annotations

import os
import time
import uuid

import pytest

from backend.database import redis_client
from backend.services.auth_service import is_jti_revoked, revoke_jti
from backend.services.job_queue import DEFAULT_STREAM, enqueue_job

_REQUIRED = os.getenv("REDIS_INTEGRATION_REQUIRED", "false").lower() == "true"


def _require_live_redis():
    client = redis_client.get_redis_client()
    if client is None:
        if _REQUIRED:
            pytest.fail(f"Expected live Redis at REDIS_URL={os.getenv('REDIS_URL')!r}, but connection failed.")
        pytest.skip("No live Redis configured/reachable (set REDIS_URL to run).")
    return client


def test_live_redis_cache_jti_ban_and_pubsub():
    client = _require_live_redis()
    suffix = uuid.uuid4().hex[:8]

    # Cache round-trip
    ckey = f"ci:fen:{suffix}"
    assert redis_client.cache_set_json(ckey, {"cp": 42, "depth": 12}, ttl_seconds=30) is True
    assert redis_client.cache_get_json(ckey) == {"cp": 42, "depth": 12}
    redis_client.cache_delete(ckey)
    assert redis_client.cache_get_json(ckey) is None

    # JTI revocation with TTL
    jti = f"ci-jti-{suffix}"
    revoke_jti(jti, ttl_seconds=2)
    assert is_jti_revoked(jti) is True
    time.sleep(2.1)
    assert is_jti_revoked(jti) is False

    # IP ban SET
    ban_ip = f"198.51.100.{int(suffix[:2], 16) % 250 + 1}"
    redis_client.ip_ban_cache_add(ban_ip)
    assert redis_client.ip_ban_cache_contains(ban_ip) is True
    redis_client.ip_ban_cache_remove(ban_ip)
    assert redis_client.ip_ban_cache_contains(ban_ip) is False

    # Pub/Sub delivery
    channel = f"room_events:ci-{suffix}"
    pubsub = client.pubsub()
    pubsub.subscribe(channel)
    try:
        # Drain subscribe confirmation
        pubsub.get_message(timeout=1.0)
        assert redis_client.publish_json(channel, {"type": "move", "san": "e4"}) == 1
        msg = pubsub.get_message(timeout=2.0)
        assert msg is not None and msg["type"] == "message"
        assert '"e4"' in msg["data"]
    finally:
        pubsub.unsubscribe(channel)
        pubsub.close()


def test_live_redis_streams_job_enqueue():
    client = _require_live_redis()
    marker = uuid.uuid4().hex[:8]

    result = enqueue_job("post_game_analysis", {"marker": marker}, backend="redis_streams")
    assert result["backend"] == "redis_streams"
    assert result["status"] == "queued"
    stream_id = result["stream_id"]

    entries = client.xrange(DEFAULT_STREAM, min=stream_id, max=stream_id)
    assert len(entries) == 1
    _id, fields = entries[0]
    assert fields["job_type"] == "post_game_analysis"
    assert marker in fields["payload"]
    client.xdel(DEFAULT_STREAM, stream_id)
