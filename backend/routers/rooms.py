"""
Rooms router — game room creation, joining, settings, and WebSocket live state.

TECHNICAL: FastAPI router for creating, joining, leaving, and updating room sessions,
plus WebSocket endpoint for sub-10ms move broadcasting and spectator synchronization.
Real persistence wired to MongoDB Atlas with fast memory-cache fallback.
WebSocket connections require a valid Bearer access token (?token=<jwt>).

PLAIN ENGLISH: Manages hosting game rooms, joining with a code, and broadcasting live moves.
               Rooms persist in MongoDB Atlas with code generation and live player pairing.

Phase: 3 | Sprint: 9-security | Author: Antigravity
"""

from __future__ import annotations

import logging
import uuid
import asyncio
import copy
import time
from datetime import datetime, timezone
from typing import Any

import chess
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.database.mongodb import get_mongo_db
from backend.database.redis_client import cache_get_json, cache_set_json, publish_json

_ROOM_REDIS_TTL_SECONDS = 86_400
INSTANCE_ID = uuid.uuid4().hex[:8]


def should_process_pubsub_event(payload: dict[str, Any]) -> bool:
    """Skips events originated by this worker instance to prevent duplicate WS echoes."""
    origin = payload.get("originInstance")
    return not (origin and origin == INSTANCE_ID)


async def run_room_pubsub_listener(stop_event: asyncio.Event) -> None:
    """Background Redis Pub/Sub subscriber forwarding remote pod updates to local WS sockets."""
    import json
    import os

    redis_url = (os.getenv("REDIS_URL") or "").strip()
    if not redis_url:
        return
    try:
        import redis.asyncio as aioredis
    except ImportError:
        logger.debug("redis.asyncio unavailable; skipping Pub/Sub listener.")
        return
    client = None
    pubsub = None
    try:
        client = aioredis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=1.0,
        )
        pubsub = client.pubsub()
        await pubsub.psubscribe("room_events:*")
        while not stop_event.is_set():
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if not msg or msg.get("type") != "pmessage":
                continue
            channel = str(msg.get("channel") or "")
            if channel.endswith(":voice"):
                continue
            raw_data = msg.get("data")
            if not raw_data:
                continue
            payload = json.loads(raw_data)
            if not isinstance(payload, dict) or not should_process_pubsub_event(payload):
                continue
            room_id = str(payload.get("roomId") or "")
            if not room_id or room_id not in _room_connections:
                continue
            room = _get_room(room_id=room_id)
            if room is not None:
                connections = list(_room_connections.get(room_id, []))
                for uid, sock in connections:
                    try:
                        await sock.send_json(_room_state(room, uid))
                    except Exception:
                        pass
    except Exception as exc:
        logger.warning("Room Pub/Sub listener stopped (%s).", exc)
    finally:
        if pubsub is not None:
            try:
                await pubsub.aclose()
            except Exception:
                pass
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                pass
from backend.models.room import CreateRoomRequest, JoinRoomRequest, RoomResponse
from backend.models.user import User
from backend.services.auth_service import bearer_scheme, decode_token, get_current_user

logger = logging.getLogger("caissaminds.rooms")
router = APIRouter(prefix="/rooms", tags=["rooms"])

# In-memory fast cache & fallback store for active rooms
_active_rooms: dict[str, dict[str, Any]] = {}
_rooms_by_code: dict[str, str] = {}  # code.upper() -> room_id
_room_connections: dict[str, list[tuple[str, WebSocket]]] = {}
_room_persist_locks: dict[str, asyncio.Lock] = {}


class RoomSettingsPatch(BaseModel):
    timeControl: str | None = None
    variant: str | None = None
    isPrivate: bool | None = None


def require_room_user(
    credentials=Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require a real signed-in account; the main app's dev guest fallback cannot pair players."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in with a unique account to create or join a live room.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return get_current_user(credentials, db)


def _clock_settings(time_control: str) -> tuple[int, int]:
    try:
        minutes, increment = (int(part) for part in time_control.split("+", 1))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Time control must use minutes+increment format.")
    if minutes < 1 or minutes > 180 or increment < 0 or increment > 60:
        raise HTTPException(status_code=400, detail="Time control is outside supported limits.")
    return minutes * 60_000, increment * 1_000


def _room_color(room: dict[str, Any], user_id: str) -> str | None:
    host_color = room.get("hostColor", "white")
    if user_id == str(room.get("hostId")):
        return host_color
    if room.get("guestId") and user_id == str(room.get("guestId")):
        return "black" if host_color == "white" else "white"
    if any(str(s.get("userId")) == user_id for s in room.get("spectators", [])):
        return "spectator"
    return None


def _players_connected(room: dict[str, Any]) -> bool:
    if not room.get("guestId"):
        return False
    connected_ids = {uid for uid, _ in _room_connections.get(room["roomId"], [])}
    return {str(room.get("hostId")), str(room.get("guestId"))}.issubset(connected_ids)


def _room_response_state(room: dict[str, Any]) -> dict[str, Any]:
    response = dict(room)
    response["playersConnected"] = _players_connected(room)
    return response


def _room_state(room: dict[str, Any], user_id: str) -> dict[str, Any]:
    white_ms = int(room.get("whiteTimeMs") or 0)
    black_ms = int(room.get("blackTimeMs") or 0)
    started = room.get("turnStartedAt")
    if room.get("status") == "active" and started is not None:
        elapsed = max(0, int(time.time() * 1000 - float(started)))
        active_key = "whiteTimeMs" if room.get("turn", "w") == "w" else "blackTimeMs"
        active_ms = max(0, int(room.get(active_key) or 0) - elapsed)
        if active_key == "whiteTimeMs":
            white_ms = active_ms
        else:
            black_ms = active_ms
        if active_ms == 0:
            room[active_key] = 0
            room["status"] = "finished"
            room["result"] = "0-1" if active_key == "whiteTimeMs" else "1-0"
            room["turnStartedAt"] = None
            _save_room(room)

    return {
        "type": "state",
        "roomId": room["roomId"],
        "code": room["code"],
        "status": room.get("status", "waiting"),
        "fen": room.get("currentFen") or chess.STARTING_FEN,
        "moves": room.get("moves", []),
        "turn": room.get("turn", "w"),
        "color": _room_color(room, user_id),
        "hostColor": room.get("hostColor", "white"),
        "whiteId": str(room.get("whiteId")) if room.get("whiteId") else None,
        "blackId": str(room.get("blackId")) if room.get("blackId") else None,
        "hostId": str(room.get("hostId")),
        "guestId": str(room.get("guestId")) if room.get("guestId") else None,
        "playersConnected": _players_connected(room),
        "whiteName": room.get("whiteName") or "Host",
        "blackName": room.get("blackName") or "Waiting for challenger",
        "whiteTimeMs": white_ms,
        "blackTimeMs": black_ms,
        "result": room.get("result"),
        "drawOfferBy": str(room.get("drawOfferBy")) if room.get("drawOfferBy") else None,
        "drawOfferByName": room.get("drawOfferByName"),
    }


async def _broadcast_room(room: dict[str, Any]) -> None:
    connections = list(_room_connections.get(room["roomId"], []))
    stale: list[WebSocket] = []

    async def send_state(user_id: str, socket: WebSocket) -> None:
        try:
            await socket.send_json(_room_state(room, user_id))
        except Exception:
            stale.append(socket)

    await asyncio.gather(*(send_state(user_id, socket) for user_id, socket in connections))
    publish_json(
        f"room_events:{room['roomId']}",
        {
            "type": "state",
            "roomId": room["roomId"],
            "fen": room.get("currentFen"),
            "status": room.get("status"),
            "originInstance": INSTANCE_ID,
        },
    )
    if stale:
        _room_connections[room["roomId"]] = [
            (uid, socket) for uid, socket in _room_connections.get(room["roomId"], []) if socket not in stale
        ]


def _get_room(room_id: str = "", code: str = "") -> dict[str, Any] | None:
    """Helper to load room from cache or MongoDB Atlas."""
    if code:
        code_upper = code.upper()
        if code_upper in _rooms_by_code:
            rid = _rooms_by_code[code_upper]
            if rid in _active_rooms:
                return _active_rooms[rid]
        redis_rid = cache_get_json(f"room_code:{code_upper}")
        if isinstance(redis_rid, str) and redis_rid:
            redis_room = cache_get_json(f"room:{redis_rid}")
            if isinstance(redis_room, dict):
                _active_rooms[redis_room["roomId"]] = redis_room
                _rooms_by_code[redis_room["code"]] = redis_room["roomId"]
                return redis_room
        try:
            db = get_mongo_db()
            doc = db.rooms.find_one({"code": code_upper})
            if doc:
                doc.pop("_id", None)
                _active_rooms[doc["roomId"]] = doc
                _rooms_by_code[doc["code"]] = doc["roomId"]
                return doc
        except Exception:
            pass
        return None

    if room_id and room_id in _active_rooms:
        return _active_rooms[room_id]

    if room_id:
        redis_room = cache_get_json(f"room:{room_id}")
        if isinstance(redis_room, dict):
            _active_rooms[redis_room["roomId"]] = redis_room
            _rooms_by_code[redis_room["code"]] = redis_room["roomId"]
            return redis_room

    try:
        db = get_mongo_db()
        doc = db.rooms.find_one({"roomId": room_id})
        if doc:
            doc.pop("_id", None)
            _active_rooms[doc["roomId"]] = doc
            _rooms_by_code[doc["code"]] = doc["roomId"]
            return doc
    except Exception:
        pass
    return None


def _save_room(room_data: dict[str, Any]) -> None:
    """Helper to persist room to cache and MongoDB Atlas."""
    _cache_room(room_data)
    _persist_room_to_mongo(room_data)


def _cache_room(room_data: dict[str, Any]) -> None:
    rid = room_data["roomId"]
    code = room_data["code"]
    _active_rooms[rid] = room_data
    _rooms_by_code[code] = rid
    cache_set_json(f"room:{rid}", room_data, ttl_seconds=_ROOM_REDIS_TTL_SECONDS)
    cache_set_json(f"room_code:{code}", rid, ttl_seconds=_ROOM_REDIS_TTL_SECONDS)


def _persist_room_to_mongo(room_data: dict[str, Any]) -> None:
    rid = room_data["roomId"]
    try:
        db = get_mongo_db()
        db.rooms.update_one({"roomId": rid}, {"$set": room_data}, upsert=True)
    except Exception as exc:
        logger.debug("MongoDB rooms upsert fallback: %s", exc)


async def _persist_room_snapshot(room_data: dict[str, Any]) -> None:
    """Write snapshots per room in order without blocking live move delivery."""
    room_id = room_data["roomId"]
    lock = _room_persist_locks.setdefault(room_id, asyncio.Lock())
    async with lock:
        await asyncio.to_thread(_persist_room_to_mongo, copy.deepcopy(room_data))


@router.post("", response_model=RoomResponse)
def create_room_endpoint(
    payload: CreateRoomRequest,
    current_user: User = Depends(require_room_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Instantiates new room document with unique code and host assignment.
               Persists to MongoDB Atlas and memory cache.
    PLAIN ENGLISH: Creates a new game room with an invite code so you can play with a friend.
    """
    if payload.variant != "standard":
        raise HTTPException(status_code=400, detail="Only standard chess is currently supported in live rooms.")
    base_ms, increment_ms = _clock_settings(payload.timeControl)
    host_color = payload.colorPreference if payload.colorPreference in ("white", "black") else "white"
    host_is_white = host_color == "white"
    room_id = str(uuid.uuid4())
    code = room_id[:6].upper()
    now = datetime.now(timezone.utc).isoformat()

    room_data: dict[str, Any] = {
        "roomId": room_id,
        "code": code,
        "hostId": str(current_user.id),
        "hostColor": host_color,
        "whiteId": str(current_user.id) if host_is_white else None,
        "blackId": None,
        "whiteName": current_user.username if host_is_white else "Waiting for challenger",
        "blackName": current_user.username if not host_is_white else "Waiting for challenger",
        "guestId": None,
        "status": "waiting",
        "settings": {
            "timeControl": payload.timeControl,
            "variant": payload.variant,
            "isPrivate": payload.isPrivate,
        },
        "spectators": [],
        "createdAt": now,
        "currentFen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "moves": [],
        "turn": "w",
        "whiteTimeMs": base_ms,
        "blackTimeMs": base_ms,
        "incrementMs": increment_ms,
        "turnStartedAt": None,
        "result": None,
    }

    _save_room(room_data)
    logger.info("ROOM_CREATED roomId=%s code=%s hostId=%s", room_id, code, current_user.id)
    return _room_response_state(room_data)


@router.post("/join", response_model=RoomResponse)
async def join_room_endpoint(
    payload: JoinRoomRequest,
    current_user: User = Depends(require_room_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Adds current user as guest player or spectator to room matching code.
               Updates MongoDB Atlas room document.
    PLAIN ENGLISH: Joins an existing game room using its 6-character room code.
    """
    code_upper = payload.code.upper()
    room = _get_room(code=code_upper)

    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Room with code '{code_upper}' was not found.",
        )

    now = datetime.now(timezone.utc).isoformat()

    if payload.asSpectator:
        if room.get("hostId") == str(current_user.id) or room.get("guestId") == str(current_user.id):
            raise HTTPException(status_code=400, detail="Players cannot join the same room as spectators.")
        if not any(s.get("userId") == str(current_user.id) for s in room.get("spectators", [])):
            room.setdefault("spectators", []).append({
                "userId": str(current_user.id),
                "username": current_user.username,
                "joinedAt": now,
            })
    else:
        # Joining as second player
        if room.get("hostId") == str(current_user.id):
            raise HTTPException(
                status_code=409,
                detail="You created this room. Sign in with a different account to join as the challenger.",
            )
        elif room.get("guestId") and room["guestId"] != str(current_user.id):
            raise HTTPException(status_code=409, detail="This room already has two players. Join as a spectator instead.")
        else:
            room["guestId"] = str(current_user.id)
            guest_color = "black" if room.get("hostColor", "white") == "white" else "white"
            room[f"{guest_color}Id"] = str(current_user.id)
            room[f"{guest_color}Name"] = current_user.username
            room["status"] = "active"

    _save_room(room)
    await _broadcast_room(room)
    logger.info("ROOM_JOINED roomId=%s code=%s user=%s asSpectator=%s",
                room["roomId"], code_upper, current_user.id, payload.asSpectator)
    return _room_response_state(room)


@router.get("/code/{code}", response_model=RoomResponse)
def get_room_by_code_endpoint(
    code: str,
    current_user: User = Depends(require_room_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Looks up live room session state by room code string.
    PLAIN ENGLISH: Returns the current game room state for a given code.
    """
    code_upper = code.upper()
    room = _get_room(code=code_upper)
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Room code '{code_upper}' not found.",
        )
    return _room_response_state(room)


@router.post("/{room_id}/leave")
def leave_room_endpoint(
    room_id: str,
    current_user: User = Depends(require_room_user),
) -> dict[str, str]:
    """
    TECHNICAL: Removes current user from room active players/spectators list.
    PLAIN ENGLISH: Removes you from a game room.
    """
    room = _get_room(room_id=room_id)
    if room:
        uid = str(current_user.id)
        if room.get("guestId") == uid:
            room["guestId"] = None
            room["blackId"] = None
            room["blackName"] = "Waiting for challenger"
            room["status"] = "waiting"
            room["turnStartedAt"] = None
            room["currentFen"] = chess.STARTING_FEN
            room["moves"] = []
            room["turn"] = "w"
            room["result"] = None
            room["whiteTimeMs"], room["incrementMs"] = _clock_settings(room.get("settings", {}).get("timeControl", "5+0"))
            room["blackTimeMs"] = room["whiteTimeMs"]
        room["spectators"] = [s for s in room.get("spectators", []) if s.get("userId") != uid]
        _save_room(room)

    return {"status": "left", "roomId": room_id}


@router.patch("/{room_id}/settings", response_model=RoomResponse)
def update_room_settings_endpoint(
    room_id: str,
    payload: RoomSettingsPatch,
    current_user: User = Depends(require_room_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Updates RoomSettings schema fields for host of room_id.
               Verifies caller is the host of the room.
    PLAIN ENGLISH: Updates room settings like time controls or game variant.
    """
    room = _get_room(room_id=room_id)
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")

    if room.get("hostId") != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the host can modify room settings.",
        )

    settings = room.setdefault("settings", {})
    if payload.timeControl:
        settings["timeControl"] = payload.timeControl
    if payload.variant:
        settings["variant"] = payload.variant
    if payload.isPrivate is not None:
        settings["isPrivate"] = payload.isPrivate

    _save_room(room)
    return room


@router.websocket("/ws/{room_id}")
async def room_websocket_endpoint(
    websocket: WebSocket,
    room_id: str,
    token: str = Query(default="", description="Bearer access token for authentication"),
) -> None:
    if not token:
        await websocket.close(code=1008, reason="Authentication required")
        return

    try:
        payload = decode_token(token)
        if payload.type != "access":
            await websocket.close(code=1008, reason="Invalid token type")
            return
        authenticated_user_id = str(int(payload.sub))
    except HTTPException:
        await websocket.close(code=1008, reason="Invalid or expired token")
        return

    room = _get_room(room_id=room_id)
    if not room:
        await websocket.close(code=4404, reason="Room not found")
        return
    spectator = any(str(item.get("userId")) == authenticated_user_id for item in room.get("spectators", []))
    if _room_color(room, authenticated_user_id) is None and not spectator:
        await websocket.close(code=4403, reason="Join this room before connecting")
        return
    await websocket.accept()
    _room_connections.setdefault(room_id, []).append((authenticated_user_id, websocket))
    connected_ids = {uid for uid, _ in _room_connections[room_id]}
    white_id = str(room.get("whiteId") or room.get("hostId"))
    black_id = str(room.get("blackId") or room.get("guestId"))
    if room.get("status") == "waiting":
        await websocket.send_json(_room_state(room, authenticated_user_id))
        # Host can stay connected while waiting for the challenger.
    elif room.get("turnStartedAt") is None and room.get("status") == "active" and {white_id, black_id}.issubset(connected_ids):
        room["turnStartedAt"] = time.time() * 1000
        _save_room(room)
        await _broadcast_room(room)
    else:
        await websocket.send_json(_room_state(room, authenticated_user_id))

    try:
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=1.0)
            except asyncio.TimeoutError:
                state = _room_state(room, authenticated_user_id)
                state["type"] = "clock"
                await websocket.send_json(state)
                continue

            if not isinstance(data, dict):
                continue

            action = data.get("type")
            if action in {"draw_offer", "draw_accept", "draw_decline", "resign"}:
                color = _room_color(room, authenticated_user_id)
                if color not in {"white", "black"} or room.get("status") != "active":
                    state = _room_state(room, authenticated_user_id)
                    state.update(type="error", message="Only active players can use draw or resign actions.")
                    await websocket.send_json(state)
                    continue
                if not _players_connected(room):
                    state = _room_state(room, authenticated_user_id)
                    state.update(type="error", message="Both players must be connected first.")
                    await websocket.send_json(state)
                    continue

                if action == "draw_offer":
                    existing_offer = str(room.get("drawOfferBy") or "")
                    if existing_offer and existing_offer != authenticated_user_id:
                        state = _room_state(room, authenticated_user_id)
                        state.update(type="error", message="The other player has already offered a draw. Accept or decline it.")
                        await websocket.send_json(state)
                        continue
                    room["drawOfferBy"] = authenticated_user_id
                    room["drawOfferByName"] = room.get("whiteName") if color == "white" else room.get("blackName")
                elif action == "draw_accept":
                    offer_by = str(room.get("drawOfferBy") or "")
                    if not offer_by or offer_by == authenticated_user_id:
                        state = _room_state(room, authenticated_user_id)
                        state.update(type="error", message="There is no draw offer from the other player to accept.")
                        await websocket.send_json(state)
                        continue
                    room["status"] = "finished"
                    room["result"] = "1/2-1/2"
                    room["turnStartedAt"] = None
                    room["drawOfferBy"] = None
                    room["drawOfferByName"] = None
                elif action == "draw_decline":
                    offer_by = str(room.get("drawOfferBy") or "")
                    if not offer_by or offer_by == authenticated_user_id:
                        state = _room_state(room, authenticated_user_id)
                        state.update(type="error", message="There is no opponent draw offer to decline.")
                        await websocket.send_json(state)
                        continue
                    room["drawOfferBy"] = None
                    room["drawOfferByName"] = None
                else:  # resign
                    room["status"] = "finished"
                    room["result"] = "0-1" if color == "white" else "1-0"
                    room["turnStartedAt"] = None
                    room["drawOfferBy"] = None
                    room["drawOfferByName"] = None

                _cache_room(room)
                await _broadcast_room(room)
                asyncio.create_task(_persist_room_snapshot(copy.deepcopy(room)))
                continue

            if action != "move":
                continue

            color = _room_color(room, authenticated_user_id)
            expected_color = "white" if room.get("turn", "w") == "w" else "black"
            connected_ids = {uid for uid, _ in _room_connections.get(room_id, [])}
            white_id = str(room.get("whiteId") or room.get("hostId"))
            black_id = str(room.get("blackId") or room.get("guestId"))
            if color == "spectator":
                state = _room_state(room, authenticated_user_id)
                state.update(type="error", message="Spectators cannot make moves.")
                await websocket.send_json(state)
                continue
            if not {white_id, black_id}.issubset(connected_ids):
                state = _room_state(room, authenticated_user_id)
                state.update(type="error", message="Waiting for both players to connect.")
                await websocket.send_json(state)
                continue
            if color != expected_color or room.get("status") != "active":
                state = _room_state(room, authenticated_user_id)
                state.update(type="error", message="It is not your turn.")
                await websocket.send_json(state)
                continue

            board = chess.Board(room.get("currentFen") or chess.STARTING_FEN)
            source = str(data.get("from", ""))
            destination = str(data.get("to", ""))
            raw_promotion = str(data.get("promotion", ""))
            try:
                move = chess.Move.from_uci(source + destination + (raw_promotion[:1].lower() if raw_promotion else ""))
            except ValueError:
                move = None
            if move is None or move not in board.legal_moves:
                state = _room_state(room, authenticated_user_id)
                state.update(type="error", message="That move is not legal in the current position.")
                await websocket.send_json(state)
                continue

            now_ms = time.time() * 1000
            mover_key = "whiteTimeMs" if color == "white" else "blackTimeMs"
            started = float(room.get("turnStartedAt") or now_ms)
            remaining = int(room.get(mover_key) or 0) - max(0, int(now_ms - started))
            if remaining <= 0:
                room[mover_key] = 0
                room["status"] = "finished"
                room["result"] = "0-1" if color == "white" else "1-0"
                room["turnStartedAt"] = None
                _cache_room(room)
                await _broadcast_room(room)
                asyncio.create_task(_persist_room_snapshot(copy.deepcopy(room)))
                continue

            san = board.san(move)
            board.push(move)
            room[mover_key] = remaining + int(room.get("incrementMs") or 0)
            room["currentFen"] = board.fen()
            room.setdefault("moves", []).append(san)
            room["turn"] = "b" if board.turn == chess.BLACK else "w"
            room["turnStartedAt"] = now_ms
            if board.is_game_over(claim_draw=True):
                room["status"] = "finished"
                room["result"] = board.result(claim_draw=True)
                room["turnStartedAt"] = None
                room["drawOfferBy"] = None
                room["drawOfferByName"] = None
            elif room.get("drawOfferBy") == authenticated_user_id:
                # A draw offer expires when the offering player makes another move.
                room["drawOfferBy"] = None
                room["drawOfferByName"] = None
            _cache_room(room)
            await _broadcast_room(room)
            asyncio.create_task(_persist_room_snapshot(copy.deepcopy(room)))
    except WebSocketDisconnect:
        logger.info("ROOM_SOCKET_DISCONNECTED roomId=%s userId=%s", room_id, authenticated_user_id)
    finally:
        _room_connections[room_id] = [
            (uid, socket) for uid, socket in _room_connections.get(room_id, []) if socket is not websocket
        ]
