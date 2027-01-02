"""
LiveKit SFU / WebRTC voice coaching token & signaling helper.

Wave: 6 | Voice coaching
"""

from __future__ import annotations

import os
import time
from typing import Any

from jose import jwt

from backend.database.redis_client import publish_json


def is_voice_enabled() -> bool:
    return os.getenv("VOICE_ENABLED", "false").strip().lower() == "true"


def create_livekit_room_token(room_id: str, identity: str, display_name: str, ttl_seconds: int = 3600) -> dict[str, Any]:
    """Issues an HS256 LiveKit-compatible room join token (requires LIVEKIT_* env)."""
    if not is_voice_enabled():
        raise PermissionError("Voice coaching is disabled (set VOICE_ENABLED=true).")
    api_key = (os.getenv("LIVEKIT_API_KEY") or "").strip()
    api_secret = (os.getenv("LIVEKIT_API_SECRET") or "").strip()
    server_url = (os.getenv("LIVEKIT_URL") or "").strip()
    if not api_key or not api_secret or not server_url:
        raise RuntimeError("LIVEKIT_API_KEY, LIVEKIT_API_SECRET, and LIVEKIT_URL must be configured.")

    now = int(time.time())
    claims = {
        "iss": api_key,
        "sub": identity,
        "name": display_name,
        "nbf": now,
        "exp": now + max(60, int(ttl_seconds)),
        "video": {
            "roomJoin": True,
            "room": room_id,
            "canPublish": True,
            "canSubscribe": True,
        },
    }
    token = jwt.encode(claims, api_secret, algorithm="HS256")
    return {"url": server_url, "roomId": room_id, "token": token, "expiresAt": claims["exp"]}


def relay_voice_signal(room_id: str, sender_id: str, signal_type: str, data: dict[str, Any]) -> int:
    """Relays WebRTC offer/answer/ice-candidate over Redis Pub/Sub."""
    if signal_type not in ("offer", "answer", "ice-candidate", "mute", "unmute"):
        raise ValueError(f"Unsupported voice signal type: {signal_type!r}")
    return publish_json(
        f"room_events:{room_id}:voice",
        {"type": signal_type, "senderId": sender_id, "data": data},
    )
