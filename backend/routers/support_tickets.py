from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.models.user import User
from backend.services.auth_service import get_current_user
from security.admin_panel.routers.crypto_tickets import (
    TicketCreateRequest, _create_secure_ticket, _database_path, _decrypt_ticket_payload,
    _ensure_ticket_table, _signed_data,
)
from security.complete.crypto_core import encrypt_managed_ticket, export_public_key, sha256_digest
from security.anomaly.anomaly_logger import AnomalyLogger
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

router = APIRouter(prefix="/support", tags=["support tickets"])


class UserReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


def _public_ticket(ticket_id: str, row, payload: dict) -> dict:
    return {
        "ticket_id": ticket_id,
        "title": row["title"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "status": "COMPLETED" if row["status"] == "COMPLETED" else "OPEN",
        "description": payload.get("description", ""),
        "messages": payload.get("messages", []),
        "image_b64": payload.get("image_b64"),
        "image_filename": payload.get("image_filename"),
        "image_mime": payload.get("image_mime"),
    }


@router.post("/tickets", status_code=201)
async def create_ticket(payload: TicketCreateRequest, request: Request, user: User = Depends(get_current_user)):
    ip = request.client.host if request.client else "unknown"
    return await _create_secure_ticket(payload, ip, int(user.id))


@router.get("/tickets")
def list_my_tickets(user: User = Depends(get_current_user)):
    path = _database_path()
    if not path.exists():
        return {"tickets": []}
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        _ensure_ticket_table(connection)
        rows = connection.execute(
            "SELECT ticket_id, title, created_at, updated_at, status, has_image FROM encrypted_support_tickets WHERE owner_user_id = ? ORDER BY created_at DESC",
            (int(user.id),),
        ).fetchall()
    return {"tickets": [dict(row) | {"image_attached": bool(row["has_image"])} for row in rows]}


@router.get("/tickets/{ticket_id}")
def get_my_ticket(ticket_id: str, user: User = Depends(get_current_user)):
    canonical_id, row, payload = _decrypt_ticket_payload(ticket_id, int(user.id))
    return _public_ticket(canonical_id, row, payload)


@router.post("/tickets/{ticket_id}/replies")
def reply_to_my_ticket(ticket_id: str, request: Request, reply_request: UserReplyRequest, user: User = Depends(get_current_user)):
    operation_started = time.perf_counter_ns()
    canonical_id, row, payload = _decrypt_ticket_payload(ticket_id, int(user.id))
    if row["status"] == "COMPLETED":
        raise HTTPException(status_code=409, detail="This ticket is completed and can no longer receive replies.")
    created_at = datetime.now(timezone.utc).isoformat()
    reply = {"author": "customer", "message": reply_request.message, "created_at": created_at}
    messages = payload.get("messages", [])
    messages.append(reply)
    payload["messages"] = messages
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    encrypt_started = time.perf_counter_ns()
    salt, nonce, ciphertext, wrapped_key = encrypt_managed_ticket(plaintext, canonical_id)
    encrypt_ms = (time.perf_counter_ns() - encrypt_started) / 1_000_000
    sign_started = time.perf_counter_ns()
    signing_key = ec.generate_private_key(ec.SECP256R1())
    signed = _signed_data(canonical_id, salt, nonce, ciphertext)
    signature = signing_key.sign(signed, ec.ECDSA(hashes.SHA256()))
    signature_ms = (time.perf_counter_ns() - sign_started) / 1_000_000
    updated_at = created_at
    status = "OPEN"
    database_path = _database_path()
    database_started = time.perf_counter_ns()
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        connection.execute(
            """UPDATE encrypted_support_tickets SET salt=?, nonce=?, ciphertext=?, wrapped_key=?,
               content_sha256=?, signature=?, public_key=?, status=?, updated_at=?
               WHERE ticket_id=? AND owner_user_id=? AND status != 'COMPLETED' AND updated_at=?""",
            (salt, nonce, ciphertext, wrapped_key, sha256_digest(plaintext), signature,
             export_public_key(signing_key), status, updated_at, canonical_id, int(user.id), row["updated_at"]),
        )
        if connection.total_changes == 0:
            raise HTTPException(status_code=409, detail="The ticket changed while you were replying. Refresh and try again.")
        connection.commit()
    database_ms = (time.perf_counter_ns() - database_started) / 1_000_000
    operation_ms = (time.perf_counter_ns() - operation_started) / 1_000_000
    source_ip = request.client.host if request.client else "unknown"
    AnomalyLogger(db_path=str(database_path)).log_event(
        event_type="TICKET_CUSTOMER_REPLIED",
        source_ip=source_ip,
        severity="LOW",
        destination=f"/support/tickets/{canonical_id}",
        details={
            "ticket_id": canonical_id,
            "operation_ms": operation_ms,
            "encrypt_ms": encrypt_ms,
            "signature_ms": signature_ms,
            "database_write_ms": database_ms,
            "payload_bytes": len(plaintext),
            "reply_count": len(messages),
            "status": status,
        },
    )
    return {"ticket": _public_ticket(canonical_id, row, payload), "reply": reply, "status": status, "updated_at": updated_at}
