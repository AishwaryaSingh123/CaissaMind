"""
Redis hot-state, caching, Pub/Sub, and TTL store client module.

TECHNICAL: Singleton Redis manager activated only when REDIS_URL is configured.
Provides short-timeout operations for JSON caching (canonical-FEN evals, rooms),
TTL-bounded JWT JTI revocation, fast IP-ban SET checks, Pub/Sub room fanout,
and Redis Streams job dispatch. Gracefully falls back to thread-safe, TTL-pruned
in-memory structures when Redis is unconfigured or unreachable.

PLAIN ENGLISH: Fast shared memory layer for live rooms, cached chess evals,
logged-out tokens, and blocked IPs — falls back safely in local dev without Redis.

Wave: 1 | Performance-first hot state
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any

logger = logging.getLogger("caissaminds.redis")

_redis_client: Any = None
_redis_url_loaded: str | None = None
_redis_disabled_until: float = 0.0
_lock = threading.Lock()

# Thread-safe TTL-pruned in-memory fallbacks (used when REDIS_URL is unset/offline)
_mem_kv: dict[str, tuple[str, float]] = {}  # key -> (json_str, expires_at_mono)
_mem_sets: dict[str, set[str]] = {}
_BANNED_IPS_KEY = "security:banned_ips"
_RETRY_COOLDOWN_SECONDS = 15.0


def get_redis_url() -> str:
    return (os.getenv("REDIS_URL") or "").strip()


def is_redis_enabled() -> bool:
    return bool(get_redis_url())


def reset_redis_client_for_tests(fake_client: Any = None) -> None:
    """Inject a mock Redis client or clear cached state (test helper)."""
    global _redis_client, _redis_url_loaded, _redis_disabled_until
    with _lock:
        _redis_client = fake_client
        _redis_url_loaded = get_redis_url() if fake_client is not None else None
        _redis_disabled_until = 0.0
        _mem_kv.clear()
        _mem_sets.clear()


def get_redis_client():
    """
    Lazy-loads and returns a Redis client when REDIS_URL is explicitly configured.
    Returns None when disabled, redis-py is absent, or temporarily unreachable.
    """
    global _redis_client, _redis_url_loaded, _redis_disabled_until
    url = get_redis_url()
    with _lock:
        if _redis_client is not None and (_redis_url_loaded == url or url == ""):
            return _redis_client
        if not url:
            return None
        if time.monotonic() < _redis_disabled_until:
            return None
        try:
            import redis

            client = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=float(os.getenv("REDIS_CONNECT_TIMEOUT", "0.5")),
                socket_timeout=float(os.getenv("REDIS_SOCKET_TIMEOUT", "0.5")),
            )
            client.ping()
            _redis_client = client
            _redis_url_loaded = url
            logger.info("REDIS_CONNECTED: Connected to Redis at %s", url.split("@")[-1])
            return _redis_client
        except Exception as exc:
            _redis_disabled_until = time.monotonic() + _RETRY_COOLDOWN_SECONDS
            logger.warning("Redis unavailable (%s) — using in-memory TTL fallback.", exc)
            _redis_client = None
            return None


def _mark_redis_error(exc: Exception) -> None:
    global _redis_client, _redis_disabled_until
    with _lock:
        _redis_client = None
        _redis_disabled_until = time.monotonic() + _RETRY_COOLDOWN_SECONDS
    logger.warning("Redis operation failed (%s) — falling back temporarily.", exc)


def _prune_mem_kv_locked(now: float) -> None:
    expired = [k for k, (_, exp) in _mem_kv.items() if exp <= now]
    for k in expired:
        del _mem_kv[k]


def cache_get_json(key: str) -> Any | None:
    client = get_redis_client()
    if client is not None:
        try:
            raw = client.get(key)
            return json.loads(raw) if raw is not None else None
        except Exception as exc:
            _mark_redis_error(exc)
    now = time.monotonic()
    with _lock:
        entry = _mem_kv.get(key)
        if entry is None:
            return None
        raw, exp = entry
        if exp <= now:
            del _mem_kv[key]
            return None
        return json.loads(raw)


def cache_set_json(key: str, value: Any, ttl_seconds: int = 3600) -> bool:
    ttl = max(1, int(ttl_seconds))
    raw = json.dumps(value)
    client = get_redis_client()
    if client is not None:
        try:
            client.setex(key, ttl, raw)
            return True
        except Exception as exc:
            _mark_redis_error(exc)
    now = time.monotonic()
    with _lock:
        if len(_mem_kv) > 2048:
            _prune_mem_kv_locked(now)
        _mem_kv[key] = (raw, now + ttl)
    return True


def cache_delete(key: str) -> None:
    client = get_redis_client()
    if client is not None:
        try:
            client.delete(key)
        except Exception as exc:
            _mark_redis_error(exc)
    with _lock:
        _mem_kv.pop(key, None)


def revoke_key_with_ttl(key: str, ttl_seconds: int) -> None:
    """Stores a revocation marker with bounded TTL (no unbounded memory growth)."""
    ttl = max(1, int(ttl_seconds))
    client = get_redis_client()
    if client is not None:
        try:
            client.setex(key, ttl, "1")
            return
        except Exception as exc:
            _mark_redis_error(exc)
    now = time.monotonic()
    with _lock:
        if len(_mem_kv) > 4096:
            _prune_mem_kv_locked(now)
        _mem_kv[key] = ("1", now + ttl)


def is_key_revoked(key: str) -> bool:
    client = get_redis_client()
    if client is not None:
        try:
            return bool(client.exists(key))
        except Exception as exc:
            _mark_redis_error(exc)
    now = time.monotonic()
    with _lock:
        entry = _mem_kv.get(key)
        if entry is None:
            return False
        _, exp = entry
        if exp <= now:
            del _mem_kv[key]
            return False
        return True


def ip_ban_cache_add(ip_address: str) -> None:
    client = get_redis_client()
    if client is not None:
        try:
            client.sadd(_BANNED_IPS_KEY, ip_address)
            return
        except Exception as exc:
            _mark_redis_error(exc)
    with _lock:
        _mem_sets.setdefault(_BANNED_IPS_KEY, set()).add(ip_address)


def ip_ban_cache_remove(ip_address: str) -> None:
    client = get_redis_client()
    if client is not None:
        try:
            client.srem(_BANNED_IPS_KEY, ip_address)
        except Exception as exc:
            _mark_redis_error(exc)
    with _lock:
        if _BANNED_IPS_KEY in _mem_sets:
            _mem_sets[_BANNED_IPS_KEY].discard(ip_address)


def ip_ban_cache_contains(ip_address: str) -> bool | None:
    """
    Returns True/False if Redis answers authoritatively, or None when Redis is
    not active so the firewall can consult BannedIPStore directly.
    """
    client = get_redis_client()
    if client is not None:
        try:
            return bool(client.sismember(_BANNED_IPS_KEY, ip_address))
        except Exception as exc:
            _mark_redis_error(exc)
    with _lock:
        if _BANNED_IPS_KEY in _mem_sets and ip_address in _mem_sets[_BANNED_IPS_KEY]:
            return True
    return None


def publish_json(channel: str, payload: dict[str, Any]) -> int:
    """Publishes an event to a Redis Pub/Sub channel (no-op returning 0 when offline)."""
    client = get_redis_client()
    if client is None:
        return 0
    try:
        return int(client.publish(channel, json.dumps(payload)))
    except Exception as exc:
        _mark_redis_error(exc)
        return 0


def redis_xadd(stream: str, fields: dict[str, str], maxlen: int = 10_000) -> str | None:
    """Appends an entry to a Redis Stream with approximate maxlen trimming."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        return str(client.xadd(stream, fields, maxlen=maxlen, approximate=True))
    except Exception as exc:
        _mark_redis_error(exc)
        return None
