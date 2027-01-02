"""Live Qdrant REST + Redis integration tests for Wave 3 (run by ci-wave3.yml)."""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from backend.database import redis_client
from backend.rag.corpus import CHESS_CONCEPTS_CORPUS
from backend.rag.vector_store import search_qdrant, upsert_qdrant_documents

_REQUIRED = os.getenv("QDRANT_INTEGRATION_REQUIRED", "false").lower() == "true"


def _require_qdrant_url() -> str:
    url = (os.getenv("QDRANT_URL") or "").strip().rstrip("/")
    if not url:
        if _REQUIRED:
            pytest.fail("QDRANT_URL must be set when QDRANT_INTEGRATION_REQUIRED=true.")
        pytest.skip("No live Qdrant configured (set QDRANT_URL to run).")
    try:
        resp = httpx.get(f"{url}/collections", timeout=2.0)
        resp.raise_for_status()
    except Exception as exc:
        if _REQUIRED:
            pytest.fail(f"Expected live Qdrant at {url}, got error: {exc}")
        pytest.skip(f"Qdrant unreachable at {url}: {exc}")
    return url


def test_live_qdrant_upsert_search_filter_and_cleanup():
    url = _require_qdrant_url()
    collection = f"ci_concepts_{uuid.uuid4().hex[:8]}"
    try:
        count = upsert_qdrant_documents(CHESS_CONCEPTS_CORPUS, base_url=url, collection=collection)
        assert count == len(CHESS_CONCEPTS_CORPUS)

        hits = search_qdrant(
            "rook activity behind passed pawn",
            top_k=3,
            phase="endgame",
            base_url=url,
            collection=collection,
        )
        assert len(hits) >= 1
        assert hits[0]["backend"] == "qdrant"
        assert hits[0]["phase"] == "endgame"
        assert hits[0]["topic"] == "rook_activity_endgame"
    finally:
        httpx.delete(f"{url}/collections/{collection}", timeout=5.0)


def test_live_redis_coaching_cache_roundtrip():
    client = redis_client.get_redis_client()
    if client is None:
        if _REQUIRED:
            pytest.fail("Expected live Redis for Wave 3 coaching cache integration test.")
        pytest.skip("No live Redis configured.")
    key = f"coach:ci:{uuid.uuid4().hex[:8]}"
    payload = {"summary": "Play e4 to control the center.", "cached": False}
    assert redis_client.cache_set_json(key, payload, ttl_seconds=30) is True
    assert redis_client.cache_get_json(key) == payload
    redis_client.cache_delete(key)
