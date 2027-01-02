"""
Rate-limiter singleton — shared between main.py and all routers.

Uses Redis storage automatically when REDIS_URL is configured (shared across
multiple Uvicorn workers/pods), and falls back cleanly to in-memory storage
when REDIS_URL is unset for local dev and CI tests.
"""

from __future__ import annotations

import os

from slowapi import Limiter
from slowapi.util import get_remote_address


def get_limiter_storage_uri() -> str:
    redis_url = (os.getenv("REDIS_URL") or "").strip()
    if not redis_url:
        return "memory://"
    try:
        import redis

        client = redis.Redis.from_url(redis_url, socket_connect_timeout=0.3, socket_timeout=0.3)
        client.ping()
        client.close()
        return redis_url
    except Exception:
        return "memory://"


limiter = Limiter(key_func=get_remote_address, storage_uri=get_limiter_storage_uri())
