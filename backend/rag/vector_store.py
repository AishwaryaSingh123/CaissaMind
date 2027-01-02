"""
Vector store abstraction for chess coaching RAG (Qdrant + local fallback).

TECHNICAL: Uses deterministic 64-dim hashed token/bigram unit-norm embeddings so
local tests and live Qdrant share identical vector geometry with zero heavy
ML model downloads. Replace embed_text() with a hosted/local embedding model
later without changing store interfaces.

  VECTOR_STORE=local   (default; in-memory cosine scan over curated corpus)
  VECTOR_STORE=qdrant  (live Qdrant HTTP REST API via httpx; falls back cleanly
                        if QDRANT_URL is unreachable unless required)

Wave: 3 | Replaces ChromaDB with Qdrant HNSW
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
from typing import Any

import httpx

from backend.rag.corpus import CHESS_CONCEPTS_CORPUS

logger = logging.getLogger("caissaminds.rag")

EMBEDDING_DIM = 256
DEFAULT_COLLECTION = os.getenv("QDRANT_COLLECTION", "caissaminds_concepts")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def embed_text(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic unit-norm hashed unigram+bigram embedding vector."""
    vec = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    features = list(tokens) + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    if not features:
        return vec
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def get_vector_store_backend() -> str:
    return (os.getenv("VECTOR_STORE") or "local").strip().lower()


def get_qdrant_url() -> str:
    return (os.getenv("QDRANT_URL") or "").strip().rstrip("/")


def _qdrant_headers() -> dict[str, str]:
    api_key = (os.getenv("QDRANT_API_KEY") or "").strip()
    return {"api-key": api_key} if api_key else {}


def ensure_qdrant_collection(
    base_url: str | None = None,
    collection: str = DEFAULT_COLLECTION,
    timeout: float = 2.0,
) -> bool:
    url = (base_url or get_qdrant_url()).rstrip("/")
    if not url:
        return False
    payload = {"vectors": {"size": EMBEDDING_DIM, "distance": "Cosine"}}
    with httpx.Client(timeout=timeout, headers=_qdrant_headers()) as client:
        resp = client.get(f"{url}/collections/{collection}")
        if resp.status_code == 200:
            return True
        create = client.put(f"{url}/collections/{collection}", json=payload)
        create.raise_for_status()
        return True


def upsert_qdrant_documents(
    docs: list[dict[str, Any]],
    *,
    base_url: str | None = None,
    collection: str = DEFAULT_COLLECTION,
    timeout: float = 5.0,
) -> int:
    url = (base_url or get_qdrant_url()).rstrip("/")
    if not url:
        raise RuntimeError("QDRANT_URL must be configured to upsert documents to Qdrant.")
    ensure_qdrant_collection(url, collection, timeout=timeout)
    points = [
        {
            "id": int(doc["id"]),
            "vector": embed_text(f"{doc.get('topic', '')} {doc.get('phase', '')} {doc['text']}"),
            "payload": {
                "topic": doc.get("topic", ""),
                "phase": doc.get("phase", ""),
                "archetype": doc.get("archetype", "Universal"),
                "text": doc["text"],
            },
        }
        for doc in docs
    ]
    with httpx.Client(timeout=timeout, headers=_qdrant_headers()) as client:
        resp = client.put(f"{url}/collections/{collection}/points?wait=true", json={"points": points})
        resp.raise_for_status()
    return len(points)


def search_local(
    query: str,
    *,
    top_k: int = 3,
    phase: str | None = None,
    archetype: str | None = None,
) -> list[dict[str, Any]]:
    qvec = embed_text(query)
    scored: list[dict[str, Any]] = []
    for doc in CHESS_CONCEPTS_CORPUS:
        if phase and doc["phase"] != phase:
            continue
        dvec = embed_text(f"{doc['topic']} {doc['phase']} {doc['text']}")
        score = _cosine_similarity(qvec, dvec)
        if archetype and doc["archetype"] == archetype:
            score += 0.12  # gentle archetype affinity boost
        scored.append({**doc, "score": round(score, 4), "backend": "local"})
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[: max(1, top_k)]


def search_qdrant(
    query: str,
    *,
    top_k: int = 3,
    phase: str | None = None,
    base_url: str | None = None,
    collection: str = DEFAULT_COLLECTION,
    timeout: float = 2.0,
) -> list[dict[str, Any]]:
    url = (base_url or get_qdrant_url()).rstrip("/")
    if not url:
        raise RuntimeError("QDRANT_URL must be configured when VECTOR_STORE=qdrant.")
    body: dict[str, Any] = {
        "vector": embed_text(query),
        "limit": max(1, top_k),
        "with_payload": True,
    }
    if phase:
        body["filter"] = {"must": [{"key": "phase", "match": {"value": phase}}]}
    with httpx.Client(timeout=timeout, headers=_qdrant_headers()) as client:
        resp = client.post(f"{url}/collections/{collection}/points/search", json=body)
        resp.raise_for_status()
        hits = resp.json().get("result", [])
    return [
        {
            "id": h.get("id"),
            "score": round(float(h.get("score", 0.0)), 4),
            "topic": (h.get("payload") or {}).get("topic", ""),
            "phase": (h.get("payload") or {}).get("phase", ""),
            "archetype": (h.get("payload") or {}).get("archetype", "Universal"),
            "text": (h.get("payload") or {}).get("text", ""),
            "backend": "qdrant",
        }
        for h in hits
    ]


def retrieve_concepts(
    query: str,
    *,
    top_k: int = 3,
    phase: str | None = None,
    archetype: str | None = None,
) -> list[dict[str, Any]]:
    """Retrieves relevant chess concepts from Qdrant or local fallback."""
    if get_vector_store_backend() == "qdrant" and get_qdrant_url():
        try:
            hits = search_qdrant(query, top_k=top_k, phase=phase)
            if hits:
                return hits
        except Exception as exc:
            logger.warning("Qdrant search failed (%s) — falling back to local RAG store.", exc)
    return search_local(query, top_k=top_k, phase=phase, archetype=archetype)
