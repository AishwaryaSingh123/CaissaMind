"""
Omnichannel webhooks (Telegram, WhatsApp, Instagram, Discord), LiveKit voice,
and fair-play live companion daemon status router.

Wave: 6 | Comms & live companion
"""

from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from backend.limiter import limiter
from backend.models.user import User
from backend.services.auth_service import get_current_user
from backend.services.omnichannel_service import (
    handle_inbound_message,
    parse_discord_interaction,
    parse_meta_webhook,
    parse_telegram_update,
    verify_discord_signature,
    verify_meta_signature,
    verify_telegram_secret,
)
from backend.services.voice_service import create_livekit_room_token, relay_voice_signal

router = APIRouter(prefix="/comms", tags=["comms"])


def _flag(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() == "true"


# ── Telegram Bot Webhook ──────────────────────────────────────────────────────
@router.post("/webhooks/telegram")
@limiter.limit("120/minute")
async def telegram_webhook(request: Request) -> dict[str, Any]:
    if not _flag("TELEGRAM_BOT_ENABLED"):
        raise HTTPException(status_code=503, detail="Telegram bot is disabled.")
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
    if not verify_telegram_secret(request.headers.get("X-Telegram-Bot-Api-Secret-Token"), secret):
        raise HTTPException(status_code=401, detail="Invalid Telegram webhook secret.")
    payload = await request.json()
    msg = parse_telegram_update(payload)
    if msg is None:
        return {"ok": True, "ignored": True}
    return {"ok": True, **handle_inbound_message(msg)}


# ── WhatsApp Business Cloud Webhook ───────────────────────────────────────────
@router.get("/webhooks/whatsapp")
def whatsapp_verify(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
):
    expected = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    if hub_mode == "subscribe" and expected and hub_verify_token == expected:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="WhatsApp verification failed.")


@router.post("/webhooks/whatsapp")
@limiter.limit("120/minute")
async def whatsapp_webhook(request: Request) -> dict[str, Any]:
    if not _flag("WHATSAPP_BOT_ENABLED"):
        raise HTTPException(status_code=503, detail="WhatsApp bot is disabled.")
    raw = await request.body()
    app_secret = os.getenv("META_APP_SECRET", "")
    if not verify_meta_signature(raw, request.headers.get("X-Hub-Signature-256"), app_secret):
        raise HTTPException(status_code=401, detail="Invalid Meta webhook signature.")
    msg = parse_meta_webhook("whatsapp", json.loads(raw.decode("utf-8")))
    if msg is None:
        return {"ok": True, "ignored": True}
    return {"ok": True, **handle_inbound_message(msg)}


# ── Instagram Messaging (Meta Graph) Webhook ──────────────────────────────────
@router.get("/webhooks/instagram")
def instagram_verify(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
):
    expected = os.getenv("INSTAGRAM_VERIFY_TOKEN", "")
    if hub_mode == "subscribe" and expected and hub_verify_token == expected:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Instagram verification failed.")


@router.post("/webhooks/instagram")
@limiter.limit("120/minute")
async def instagram_webhook(request: Request) -> dict[str, Any]:
    if not _flag("INSTAGRAM_BOT_ENABLED"):
        raise HTTPException(status_code=503, detail="Instagram bot is disabled.")
    raw = await request.body()
    app_secret = os.getenv("META_APP_SECRET", "")
    if not verify_meta_signature(raw, request.headers.get("X-Hub-Signature-256"), app_secret):
        raise HTTPException(status_code=401, detail="Invalid Meta webhook signature.")
    msg = parse_meta_webhook("instagram", json.loads(raw.decode("utf-8")))
    if msg is None:
        return {"ok": True, "ignored": True}
    return {"ok": True, **handle_inbound_message(msg)}


# ── Discord Interactions (Ed25519) Webhook ────────────────────────────────────
@router.post("/webhooks/discord")
@limiter.limit("120/minute")
async def discord_webhook(request: Request) -> dict[str, Any]:
    if not _flag("DISCORD_BOT_ENABLED"):
        raise HTTPException(status_code=503, detail="Discord bot is disabled.")
    raw = await request.body()
    pub_key = os.getenv("DISCORD_PUBLIC_KEY", "")
    if not verify_discord_signature(
        raw,
        request.headers.get("X-Signature-Ed25519"),
        request.headers.get("X-Signature-Timestamp"),
        pub_key,
    ):
        raise HTTPException(status_code=401, detail="Invalid Discord Ed25519 signature.")
    payload = json.loads(raw.decode("utf-8"))
    kind, msg = parse_discord_interaction(payload)
    if kind == "ping":
        return {"type": 1}
    if msg is None:
        return {"type": 4, "data": {"content": "No command received."}}
    res = handle_inbound_message(msg)
    return {"type": 4, "data": {"content": res["reply"]}, "meta": res}


# ── LiveKit SFU / WebRTC Voice Coaching ───────────────────────────────────────
class VoiceTokenRequest(BaseModel):
    roomId: str = Field(..., min_length=1, max_length=128)


class VoiceSignalRequest(BaseModel):
    roomId: str = Field(..., min_length=1, max_length=128)
    type: str = Field(..., max_length=32)
    data: dict[str, Any] = Field(default_factory=dict)


@router.post("/voice/token")
@limiter.limit("30/minute")
def issue_voice_token(
    request: Request,
    payload: VoiceTokenRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return create_livekit_room_token(
            room_id=payload.roomId,
            identity=str(current_user.id),
            display_name=current_user.username,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/voice/signal")
@limiter.limit("120/minute")
def send_voice_signal(
    request: Request,
    payload: VoiceSignalRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        subscribers = relay_voice_signal(payload.roomId, str(current_user.id), payload.type, payload.data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "subscribers": subscribers}


@router.get("/daemon/status")
def daemon_status() -> dict[str, Any]:
    return {
        "enabled": _flag("LIVE_DAEMON_ENABLED"),
        "fairPlayMode": True,
        "supportedChannels": ["telegram", "whatsapp", "instagram", "discord"],
        "supportsUnregisteredOpponents": True,
    }
