"""Wave 1 tests for Redis hot-state helpers, TTL JTI revocation, FEN cache, and job queue."""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest

from backend.database import redis_client
from backend.routers import analysis as analysis_router
from backend.services.auth_service import is_jti_revoked, revoke_jti
from backend.services.job_queue import drain_inmemory_jobs, enqueue_job


class _FakeRedis:
    def __init__(self):
        self.kv: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self.published: list[tuple[str, str]] = []
        self.streams: list[tuple[str, dict[str, str]]] = []
        self.ttls: dict[str, int] = {}

    def get(self, key: str):
        return self.kv.get(key)

    def setex(self, key: str, ttl: int, value: str):
        self.kv[key] = value
        self.ttls[key] = ttl

    def delete(self, key: str):
        self.kv.pop(key, None)

    def exists(self, key: str) -> int:
        return 1 if key in self.kv else 0

    def sadd(self, key: str, val: str):
        self.sets.setdefault(key, set()).add(val)

    def srem(self, key: str, val: str):
        self.sets.get(key, set()).discard(val)

    def sismember(self, key: str, val: str) -> int:
        return 1 if val in self.sets.get(key, set()) else 0

    def publish(self, channel: str, msg: str) -> int:
        self.published.append((channel, msg))
        return 1

    def xadd(self, stream: str, fields: dict[str, str], maxlen: int = 0, approximate: bool = True) -> str:
        self.streams.append((stream, fields))
        return f"{len(self.streams)}-0"


@pytest.fixture(autouse=True)
def _clean_redis_and_queue(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    redis_client.reset_redis_client_for_tests(None)
    drain_inmemory_jobs()
    yield
    redis_client.reset_redis_client_for_tests(None)
    drain_inmemory_jobs()


def test_jti_revocation_uses_ttl_in_memory_fallback():
    revoke_jti("jti-exp-test", ttl_seconds=1)
    assert is_jti_revoked("jti-exp-test") is True
    time.sleep(1.05)
    assert is_jti_revoked("jti-exp-test") is False


def test_redis_helpers_use_injected_client_for_cache_jti_ban_and_pubsub():
    fake = _FakeRedis()
    redis_client.reset_redis_client_for_tests(fake)

    redis_client.cache_set_json("fen:1", {"cp": 25}, ttl_seconds=120)
    assert redis_client.cache_get_json("fen:1") == {"cp": 25}
    assert fake.ttls["fen:1"] == 120

    revoke_jti("jti-redis-1", ttl_seconds=90)
    assert is_jti_revoked("jti-redis-1") is True
    assert fake.ttls["jwt:revoked:jti-redis-1"] == 90

    redis_client.ip_ban_cache_add("203.0.113.9")
    assert redis_client.ip_ban_cache_contains("203.0.113.9") is True
    assert redis_client.ip_ban_cache_contains("203.0.113.10") is False
    redis_client.ip_ban_cache_remove("203.0.113.9")
    assert redis_client.ip_ban_cache_contains("203.0.113.9") is False

    assert redis_client.publish_json("room_events:r1", {"type": "move"}) == 1
    assert len(fake.published) == 1


def test_engine_analysis_caches_canonical_fen(client):
    fen_a = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    fen_b = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 5 12"
    fake_sf_lines = [{"score_cp_white": 32, "mate_in_white": None, "moves": ["e5", "Nf3"]}]

    with (
        patch.object(analysis_router._sf_client, "is_available", return_value=True),
        patch.object(analysis_router._sf_client, "analyse", return_value=fake_sf_lines) as mocked_analyse,
    ):
        r1 = client.get("/analysis/engine", params={"fen": fen_a, "depth": 10})
        r2 = client.get("/analysis/engine", params={"fen": fen_b, "depth": 10})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()
    assert mocked_analyse.call_count == 1


def test_job_queue_inmemory_redis_streams_and_kafka_guard(monkeypatch):
    q1 = enqueue_job("post_game_analysis", {"game_id": 42}, backend="inmemory")
    assert q1["backend"] == "inmemory"
    assert q1["status"] == "queued"
    drained = drain_inmemory_jobs()
    assert len(drained) == 1 and drained[0]["payload"]["game_id"] == 42

    fake = _FakeRedis()
    redis_client.reset_redis_client_for_tests(fake)
    q2 = enqueue_job("post_game_analysis", {"game_id": 99}, backend="redis_streams")
    assert q2["backend"] == "redis_streams"
    assert q2["stream_id"] == "1-0"
    assert len(fake.streams) == 1

    redis_client.reset_redis_client_for_tests(None)
    q3 = enqueue_job("post_game_analysis", {"game_id": 100}, backend="redis_streams")
    assert q3["backend"] == "inmemory" and q3["fallback_used"] is True

    monkeypatch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
    with pytest.raises(RuntimeError, match="KAFKA_BOOTSTRAP_SERVERS"):
        enqueue_job("post_game_analysis", {"game_id": 1}, backend="kafka")
