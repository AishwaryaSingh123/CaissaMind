"""
Outbound omnichannel push notification senders (official HTTP APIs only).

Supports:
  - Telegram Bot API          (TELEGRAM_BOT_TOKEN)
  - WhatsApp Business Cloud   (WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID)
  - Instagram Messaging API   (INSTAGRAM_ACCESS_TOKEN)
  - Discord Webhook / Bot     (DISCORD_WEBHOOK_URL or DISCORD_BOT_TOKEN)

Safe when unconfigured: returns {"sent": False, "reason": "unconfigured"}.
Never logs tokens or secrets.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger("caissaminds.omnichannel_senders")


def send_telegram_message(chat_id: str, text: str, *, timeout: float = 5.0) -> dict[str, Any]:
    token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token or not chat_id:
        return {"sent": False, "channel": "telegram", "reason": "unconfigured"}
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, json={"chat_id": chat_id, "text": text})
        resp.raise_for_status()
    return {"sent": True, "channel": "telegram", "status": resp.status_code}


def send_whatsapp_message(to_phone: str, text: str, *, timeout: float = 5.0) -> dict[str, Any]:
    token = (os.getenv("WHATSAPP_ACCESS_TOKEN") or "").strip()
    phone_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    if not token or not phone_id or not to_phone:
        return {"sent": False, "channel": "whatsapp", "reason": "unconfigured"}
    url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to_phone,
        "type": "text",
        "text": {"body": text},
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers={"Authorization": f"Bearer {token}"}, json=payload)
        resp.raise_for_status()
    return {"sent": True, "channel": "whatsapp", "status": resp.status_code}


def send_instagram_message(recipient_id: str, text: str, *, timeout: float = 5.0) -> dict[str, Any]:
    token = (os.getenv("INSTAGRAM_ACCESS_TOKEN") or "").strip()
    if not token or not recipient_id:
        return {"sent": False, "channel": "instagram", "reason": "unconfigured"}
    url = "https://graph.facebook.com/v21.0/me/messages"
    payload = {"recipient": {"id": recipient_id}, "message": {"text": text}}
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, params={"access_token": token}, json=payload)
        resp.raise_for_status()
    return {"sent": True, "channel": "instagram", "status": resp.status_code}


def send_discord_message(target_channel_or_webhook: str, text: str, *, timeout: float = 5.0) -> dict[str, Any]:
    webhook_url = (os.getenv("DISCORD_WEBHOOK_URL") or "").strip()
    bot_token = (os.getenv("DISCORD_BOT_TOKEN") or "").strip()
    if webhook_url:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(webhook_url, json={"content": text})
            resp.raise_for_status()
        return {"sent": True, "channel": "discord", "status": resp.status_code}
    if bot_token and target_channel_or_webhook:
        url = f"https://discord.com/api/v10/channels/{target_channel_or_webhook}/messages"
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers={"Authorization": f"Bot {bot_token}"}, json={"content": text})
            resp.raise_for_status()
        return {"sent": True, "channel": "discord", "status": resp.status_code}
    return {"sent": False, "channel": "discord", "reason": "unconfigured"}


def dispatch_notification(channel: str, target_id: str, text: str) -> dict[str, Any]:
    """Routes an outbound message to the requested official channel API."""
    ch = channel.strip().lower()
    if ch == "telegram":
        return send_telegram_message(target_id, text)
    if ch == "whatsapp":
        return send_whatsapp_message(target_id, text)
    if ch == "instagram":
        return send_instagram_message(target_id, text)
    if ch == "discord":
        return send_discord_message(target_id, text)
    return {"sent": False, "channel": ch, "reason": "unsupported_channel"}
