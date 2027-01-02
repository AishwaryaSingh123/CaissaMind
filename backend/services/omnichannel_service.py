"""
Omnichannel messaging webhook verification & command adapter.

Supports official webhook APIs for:
  - Telegram Bot API          (X-Telegram-Bot-Api-Secret-Token)
  - WhatsApp Business Cloud   (Meta X-Hub-Signature-256 HMAC-SHA256)
  - Instagram Messaging API   (Meta X-Hub-Signature-256 HMAC-SHA256)
  - Discord Interactions      (Ed25519 X-Signature-Ed25519 + X-Signature-Timestamp)

Also supports opponents who do NOT have a CaissaMinds account via lightweight
guest/external game sessions stored in Redis (with TTL in-memory fallback).

Wave: 6 | Omnichannel comms
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Any

import chess
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from backend.database.redis_client import cache_get_json, cache_set_json
from backend.services.job_queue import enqueue_job

_SESSION_TTL_SECONDS = 86_400 * 3
_EXTERNAL_URL_RE = re.compile(r"https?://(?:www\.)?(lichess\.org|chess\.com)/[^\s]+", re.IGNORECASE)


@dataclass
class InboundMessage:
    channel: str
    sender_id: str
    sender_name: str
    text: str
    is_registered_user: bool = False


def verify_telegram_secret(header_secret: str | None, expected_secret: str) -> bool:
    if not header_secret or not expected_secret:
        return False
    return hmac.compare_digest(header_secret.strip(), expected_secret.strip())


def verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verifies WhatsApp / Instagram Meta Graph webhook HMAC-SHA256 signature."""
    if not signature_header or not app_secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    provided = signature_header[len("sha256=") :].strip().lower()
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest().lower()
    return hmac.compare_digest(provided, expected)


def verify_discord_signature(
    raw_body: bytes,
    signature_hex: str | None,
    timestamp: str | None,
    public_key_hex: str,
) -> bool:
    """Verifies Discord Ed25519 interaction signature."""
    if not signature_hex or not timestamp or not public_key_hex:
        return False
    try:
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex.strip()))
        sig = bytes.fromhex(signature_hex.strip())
        pub.verify(sig, timestamp.encode("utf-8") + raw_body)
        return True
    except (ValueError, InvalidSignature):
        return False


def _guest_session_key(channel: str, sender_id: str) -> str:
    return f"ext_game:{channel}:{sender_id}"


def get_guest_session(channel: str, sender_id: str) -> dict[str, Any] | None:
    data = cache_get_json(_guest_session_key(channel, sender_id))
    return data if isinstance(data, dict) else None


def save_guest_session(channel: str, sender_id: str, session: dict[str, Any]) -> None:
    cache_set_json(_guest_session_key(channel, sender_id), session, ttl_seconds=_SESSION_TTL_SECONDS)


def parse_telegram_update(payload: dict[str, Any]) -> InboundMessage | None:
    msg = payload.get("message") or payload.get("edited_message")
    if not isinstance(msg, dict):
        return None
    text = str(msg.get("text") or "").strip()
    if not text:
        return None
    sender = msg.get("from") or {}
    return InboundMessage(
        channel="telegram",
        sender_id=str(sender.get("id") or msg.get("chat", {}).get("id") or "guest"),
        sender_name=str(sender.get("username") or sender.get("first_name") or "Guest"),
        text=text,
    )


def parse_meta_webhook(channel: str, payload: dict[str, Any]) -> InboundMessage | None:
    """Extracts the first text message from WhatsApp Business or Instagram Graph payloads."""
    entries = payload.get("entry") or []
    for entry in entries:
        # WhatsApp Cloud API format
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            messages = val.get("messages") or []
            if messages:
                m = messages[0]
                text = str((m.get("text") or {}).get("body") or "").strip()
                if text:
                    contacts = val.get("contacts") or [{}]
                    name = str((contacts[0].get("profile") or {}).get("name") or "Guest")
                    return InboundMessage(
                        channel=channel,
                        sender_id=str(m.get("from") or "guest"),
                        sender_name=name,
                        text=text,
                    )
        # Instagram Messaging format
        for event in entry.get("messaging") or []:
            msg = event.get("message") or {}
            text = str(msg.get("text") or "").strip()
            if text:
                sender_id = str((event.get("sender") or {}).get("id") or "guest")
                return InboundMessage(
                    channel=channel,
                    sender_id=sender_id,
                    sender_name=f"ig:{sender_id[:8]}",
                    text=text,
                )
    return None


def parse_discord_interaction(payload: dict[str, Any]) -> tuple[str, InboundMessage | None]:
    """Returns ('ping', None) for Discord type=1 PING, else ('command', InboundMessage)."""
    itype = payload.get("type")
    if itype == 1:
        return "ping", None
    data = payload.get("data") or {}
    cmd_name = str(data.get("name") or "").strip()
    options = data.get("options") or []
    arg = " ".join(str(opt.get("value", "")).strip() for opt in options if opt.get("value") is not None)
    text = f"/{cmd_name} {arg}".strip() if cmd_name else str(payload.get("content") or "").strip()
    user = (payload.get("member") or {}).get("user") or payload.get("user") or {}
    if not text:
        return "ignore", None
    return "command", InboundMessage(
        channel="discord",
        sender_id=str(user.get("id") or "guest"),
        sender_name=str(user.get("username") or "Guest"),
        text=text,
    )


def handle_inbound_message(msg: InboundMessage) -> dict[str, Any]:
    """
    Executes a normalized command for BOTH registered players and external
    opponents without a CaissaMinds account (fair-play compliant).
    """
    parts = msg.text.strip().split(maxsplit=1)
    cmd = parts[0].lower() if parts else ""
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/start", "/help"):
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": (
                "CaissaMinds Companion (works with or without an account!)\n"
                "Commands: /daily, /watch <lichess|chess.com URL>, /move <SAN>, /status, /review"
            ),
        }

    if cmd == "/daily":
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": "Daily puzzle ready! Open /puzzles.html or reply with your best move.",
        }

    if cmd == "/watch":
        match = _EXTERNAL_URL_RE.search(arg)
        if not match:
            return {
                "channel": msg.channel,
                "senderId": msg.sender_id,
                "guestMode": not msg.is_registered_user,
                "reply": "Please provide a public Lichess or Chess.com game URL.",
            }
        url = match.group(0)
        platform = "lichess" if "lichess" in match.group(1).lower() else "chesscom"
        session = {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "senderName": msg.sender_name,
            "platform": platform,
            "gameUrl": url,
            "fen": chess.STARTING_FEN,
            "moves": [],
            "status": "active",
            "fairPlayMode": True,
        }
        save_guest_session(msg.channel, msg.sender_id, session)
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": (
                f"Tracking {platform} game ({url}) in fair-play mode. "
                "Live alerts enabled; engine coaching unlocks after the game ends."
            ),
            "session": session,
        }

    if cmd == "/move":
        session = get_guest_session(msg.channel, msg.sender_id) or {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "senderName": msg.sender_name,
            "platform": "casual_chat",
            "fen": chess.STARTING_FEN,
            "moves": [],
            "status": "active",
            "fairPlayMode": True,
        }
        board = chess.Board(session["fen"])
        try:
            move = board.parse_san(arg)
        except ValueError:
            return {
                "channel": msg.channel,
                "senderId": msg.sender_id,
                "guestMode": not msg.is_registered_user,
                "reply": f"Illegal or unrecognized SAN move: {arg!r}.",
            }
        san = board.san(move)
        board.push(move)
        session["fen"] = board.fen()
        session["moves"].append(san)
        if board.is_game_over(claim_draw=True):
            session["status"] = "finished"
            session["result"] = board.result(claim_draw=True)
        save_guest_session(msg.channel, msg.sender_id, session)
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": f"Played {san}. Turn: {'White' if board.turn else 'Black'}. Status: {session['status']}.",
            "session": session,
        }

    if cmd == "/review":
        session = get_guest_session(msg.channel, msg.sender_id)
        if session is not None and session.get("status") == "active" and session.get("platform") in ("lichess", "chesscom"):
            return {
                "channel": msg.channel,
                "senderId": msg.sender_id,
                "guestMode": not msg.is_registered_user,
                "reply": "Fair-play guard: engine review is blocked while the online game is still active.",
                "blockedByFairPlay": True,
            }
        job = enqueue_job(
            "post_game_analysis",
            {
                "channel": msg.channel,
                "senderId": msg.sender_id,
                "gameRef": arg or (session.get("gameUrl") if session else ""),
                "moves": session.get("moves", []) if session else [],
                "guestMode": not msg.is_registered_user,
            },
        )
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": f"Post-game review queued (job {job['job_id'][:8]}).",
            "job": job,
        }

    if cmd == "/status":
        session = get_guest_session(msg.channel, msg.sender_id)
        if not session:
            return {
                "channel": msg.channel,
                "senderId": msg.sender_id,
                "guestMode": not msg.is_registered_user,
                "reply": "No active tracked game. Use /watch <url> or /move <SAN>.",
            }
        return {
            "channel": msg.channel,
            "senderId": msg.sender_id,
            "guestMode": not msg.is_registered_user,
            "reply": f"Platform: {session['platform']} | Moves: {len(session.get('moves', []))} | Status: {session['status']}.",
            "session": session,
        }

    return {
        "channel": msg.channel,
        "senderId": msg.sender_id,
        "guestMode": not msg.is_registered_user,
        "reply": "Unknown command. Try /help, /daily, /watch <url>, /move <SAN>, /status, or /review.",
    }
