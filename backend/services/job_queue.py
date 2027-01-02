"""
Async job queue abstraction for post-game analysis and background tasks.

TECHNICAL: Dispatches jobs to one of three backends selected by QUEUE_BACKEND:
  - inmemory       (default; bounded deque for local dev & unit tests)
  - redis_streams  (sub-ms XADD on caissaminds:jobs via Redis)
  - kafka          (Kafka-wire-compatible producer targeting Redpanda / Kafka)

PLAIN ENGLISH: Lets the API hand off heavy post-game chess analysis to background
workers without slowing down live requests — works with zero brokers locally and
scales to Redis Streams or Redpanda in production.

Wave: 1 | Performance-first async queue
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from backend.database.redis_client import redis_xadd

logger = logging.getLogger("caissaminds.queue")

DEFAULT_STREAM = os.getenv("REDIS_JOBS_STREAM", "caissaminds:jobs")
DEFAULT_KAFKA_TOPIC = os.getenv("KAFKA_JOBS_TOPIC", "caissaminds.jobs")
_MAX_INMEMORY_JOBS = 1000

_mem_queue: deque[dict[str, Any]] = deque(maxlen=_MAX_INMEMORY_JOBS)
_mem_lock = threading.Lock()
_kafka_producer: Any = None


def get_queue_backend() -> str:
    return (os.getenv("QUEUE_BACKEND") or "inmemory").strip().lower()


def drain_inmemory_jobs() -> list[dict[str, Any]]:
    """Returns and clears queued in-memory jobs (worker / test helper)."""
    with _mem_lock:
        items = list(_mem_queue)
        _mem_queue.clear()
        return items


def peek_inmemory_jobs() -> list[dict[str, Any]]:
    with _mem_lock:
        return list(_mem_queue)


def _get_kafka_producer():
    global _kafka_producer
    if _kafka_producer is not None:
        return _kafka_producer
    bootstrap = (os.getenv("KAFKA_BOOTSTRAP_SERVERS") or "").strip()
    if not bootstrap:
        raise RuntimeError("KAFKA_BOOTSTRAP_SERVERS must be set when QUEUE_BACKEND=kafka (Redpanda/Kafka).")
    try:
        from confluent_kafka import Producer  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "confluent-kafka is not installed; install it to use QUEUE_BACKEND=kafka (Redpanda/Kafka)."
        ) from exc
    _kafka_producer = Producer({"bootstrap.servers": bootstrap, "linger.ms": 5})
    return _kafka_producer


def enqueue_job(job_type: str, payload: dict[str, Any], *, backend: str | None = None) -> dict[str, Any]:
    """
    Enqueues a typed JSON job on the configured queue backend.

    Returns envelope metadata including job_id, backend, status, and enqueued_at.
    Falls back cleanly to inmemory if redis_streams is selected while Redis is offline.
    """
    selected = (backend if backend is not None else get_queue_backend()).strip().lower()
    job_id = str(uuid.uuid4())
    enqueued_at = datetime.now(timezone.utc).isoformat()
    envelope = {
        "job_id": job_id,
        "job_type": job_type,
        "payload": payload,
        "enqueued_at": enqueued_at,
    }

    if selected == "redis_streams":
        stream_id = redis_xadd(
            DEFAULT_STREAM,
            {
                "job_id": job_id,
                "job_type": job_type,
                "payload": json.dumps(payload),
                "enqueued_at": enqueued_at,
            },
        )
        if stream_id is not None:
            return {
                "job_id": job_id,
                "stream_id": stream_id,
                "backend": "redis_streams",
                "status": "queued",
                "enqueued_at": enqueued_at,
            }
        logger.warning("Redis Streams unavailable; falling back to in-memory queue for job %s.", job_id)
        with _mem_lock:
            _mem_queue.append(envelope)
        return {
            "job_id": job_id,
            "backend": "inmemory",
            "fallback_used": True,
            "status": "queued",
            "enqueued_at": enqueued_at,
        }

    if selected == "kafka":
        producer = _get_kafka_producer()
        producer.produce(
            DEFAULT_KAFKA_TOPIC,
            key=job_id.encode("utf-8"),
            value=json.dumps(envelope).encode("utf-8"),
        )
        producer.poll(0)
        return {
            "job_id": job_id,
            "topic": DEFAULT_KAFKA_TOPIC,
            "backend": "kafka",
            "status": "queued",
            "enqueued_at": enqueued_at,
        }

    if selected != "inmemory":
        logger.warning("Unknown QUEUE_BACKEND=%r; falling back to inmemory.", selected)

    with _mem_lock:
        _mem_queue.append(envelope)
    return {
        "job_id": job_id,
        "backend": "inmemory",
        "fallback_used": selected != "inmemory",
        "status": "queued",
        "enqueued_at": enqueued_at,
    }
