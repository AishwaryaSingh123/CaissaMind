"""Encrypted support-ticket API for the original security admin panel."""

from __future__ import annotations

import base64
import binascii
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from security.admin_panel.auth import require_admin_auth, require_ip_whitelist
from security.anomaly.anomaly_logger import AnomalyLogger
from security.complete.crypto_core import (
    decrypt_managed_ticket,
    encrypt_managed_ticket,
    export_public_key,
    sha256_digest,
)

router = APIRouter()

# ---------------------------------------------------------------------------
# Configuration constants
# ---------------------------------------------------------------------------
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MiB limit for proof images
MAX_IMAGE_BASE64_CHARS = 7_000_000
ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
}

# ---------------------------------------------------------------------------
# Pydantic request models
# ---------------------------------------------------------------------------
class TicketCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=1, max_length=20_000)
    image_b64: str | None = Field(default=None, max_length=MAX_IMAGE_BASE64_CHARS)
    image_filename: str | None = Field(default=None, max_length=180)
    image_mime: str | None = Field(default=None, max_length=80)
    # Future: idempotency_key can be supplied by the client for duplicateâ€‘ticket handling
    idempotency_key: str | None = None

class TicketReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class TicketStatusRequest(BaseModel):
    status: Literal["OPEN", "COMPLETED"]

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------
def _database_path() -> Path:
    """Return the SQLite path for ticket storage.
    The environment variable ``SECURITY_DB_PATH`` can override the default.
    """
    return Path(os.getenv("SECURITY_DB_PATH", "./data/security_events.sqlite"))

def _ensure_ticket_table(connection: sqlite3.Connection) -> None:
    """Create the ``encrypted_support_tickets`` table if it does not exist.
    New columns added for duplicateâ€‘ticket prevention are ``idempotency_key``
    (UNIQUE) and ``content_fingerprint`` (TEXT).  The ``ALTER TABLE`` guards are
    safe to run on an existing schema â€“ they will be ignored if the column already
    exists.
    """
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS encrypted_support_tickets (
            ticket_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            has_image INTEGER NOT NULL,
            salt BLOB NOT NULL,
            nonce BLOB NOT NULL,
            ciphertext BLOB NOT NULL,
            content_sha256 TEXT NOT NULL,
            signature BLOB NOT NULL,
            public_key BLOB NOT NULL,
            metrics_json TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            content_fingerprint TEXT,
            status TEXT NOT NULL DEFAULT 'OPEN',
            updated_at TEXT NOT NULL DEFAULT '',
            owner_user_id INTEGER,
            wrapped_key BLOB
        )
        """
    )
    # Add the new columns on older databases that lacked them.
    try:
        connection.execute(
            "ALTER TABLE encrypted_support_tickets ADD COLUMN idempotency_key TEXT UNIQUE"
        )
    except sqlite3.OperationalError:
        # Column already exists â€“ safe to ignore.
        pass
    try:
        connection.execute(
            "ALTER TABLE encrypted_support_tickets ADD COLUMN content_fingerprint TEXT"
        )
    except sqlite3.OperationalError:
        pass
    try:
        connection.execute(
            "ALTER TABLE encrypted_support_tickets ADD COLUMN status TEXT NOT NULL DEFAULT 'OPEN'"
        )
    except sqlite3.OperationalError:
        pass
    try:
        connection.execute(
            "ALTER TABLE encrypted_support_tickets ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''"
        )
    except sqlite3.OperationalError:
        pass
    for column, definition in (("owner_user_id", "INTEGER"), ("wrapped_key", "BLOB")):
        try:
            connection.execute(f"ALTER TABLE encrypted_support_tickets ADD COLUMN {column} {definition}")
        except sqlite3.OperationalError:
            pass

def _elapsed_ms(started_ns: int) -> float:
    """Return elapsed milliseconds (rounded to 6â€¯dp) since ``started_ns``.
    ``started_ns`` must be produced by ``time.perf_counter_ns()``.
    """
    return round((time.perf_counter_ns() - started_ns) / 1_000_000, 6)

def _signed_data(ticket_id: str, salt: bytes, nonce: bytes, ciphertext: bytes) -> bytes:
    """Build the byte sequence that is signed for a ticket.
    ``ticket_id`` is encoded as ASCII, then a NUL separator, followed by the
    encryption salt, nonce and ciphertext.
    """
    return ticket_id.encode("ascii") + b"\x00" + salt + nonce + ciphertext

def _decode_image(request: TicketCreateRequest) -> tuple[bytes | None, str | None, str | None]:
    """Validate and decode the optional proof image.
    Returns ``(image_bytes, filename, normalized_mime)`` or ``(None, None, None)``
    when no image is supplied.
    """
    if not request.image_b64 or not request.image_b64.strip():
        return None, None, None

    raw_mime = (request.image_mime or "").strip().lower()
    if not raw_mime and request.image_filename:
        ext = Path(request.image_filename).suffix.lower()
        ext_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
        }
        raw_mime = ext_map.get(ext, "")

    if raw_mime in ("image/jpg", "image/pjpeg"):
        normalized_mime = "image/jpeg"
    else:
        normalized_mime = raw_mime

    if normalized_mime not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(422, "Upload a PNG or JPEG proof image.")

    raw_b64 = request.image_b64.strip()
    if "," in raw_b64 and "base64" in raw_b64[:64]:
        raw_b64 = raw_b64.split(",", 1)[1]

    raw_b64 = "".join(raw_b64.split())
    try:
        image_bytes = base64.b64decode(raw_b64)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "Proof image must be valid Base64.") from exc
    if not image_bytes:
        raise HTTPException(422, "Proof image must not be empty.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Proof image exceeds the 5 MiB limit.")
    image_filename = request.image_filename or "proof-image.png"
    return image_bytes, image_filename, normalized_mime

def _log_crypto_event(
    database_path: Path,
    event_type: str,
    source_ip: str,
    ticket_id: str,
    operation_ms: float,
    *,
    severity: str = "LOW",
    **details: object,
) -> None:
    """Log a cryptoâ€‘related event via ``AnomalyLogger``.
    ``details`` is merged into the event payload.  ``operation_ms`` is the elapsed
    time for the operation that triggered the log.
    """
    event_logger = AnomalyLogger(db_path=str(database_path))
    event_logger.log_event(
        event_type=event_type,
        source_ip=source_ip,
        severity=severity,
        destination=f"/admin/tickets/{ticket_id}",
        details={
            "ticket_id": ticket_id,
            "operation_ms": operation_ms,
            **details,
        },
    )

# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------
async def _create_secure_ticket(request: TicketCreateRequest, ip: str, owner_user_id: int | None = None) -> dict:
    """Encrypt, hash, and sign ticket content before storing it.
    Returns a JSON payload with the generated ticket ID, ciphertext and other
    metadata.  No plaintext is ever persisted.
    """
    ticket_started_ns = time.perf_counter_ns()
    image_bytes, image_filename, image_mime = _decode_image(request)
    # Use uuid4 for now â€“ later we may replace with a secretsâ€‘based token.
    ticket_id = str(uuid4())
    plaintext = json.dumps(
        {
            "description": request.description,
            "image_b64": base64.b64encode(image_bytes).decode("ascii") if image_bytes else None,
            "image_filename": image_filename,
            "image_mime": image_mime,
            "messages": [],
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    # Encryption
    encrypt_started = time.perf_counter_ns()
    salt, nonce, ciphertext, wrapped_key = encrypt_managed_ticket(plaintext, ticket_id)
    encrypted = type("ManagedCiphertext", (), {"salt": salt, "nonce": nonce, "ciphertext": ciphertext})()
    encrypt_ms = _elapsed_ms(encrypt_started)

    # Hashing (SHAâ€‘256 of the plaintext)
    hash_started = time.perf_counter_ns()
    content_hash = sha256_digest(plaintext)
    hash_ms = _elapsed_ms(hash_started)

    # Signature generation (ECDSAâ€‘P256)
    key_started = time.perf_counter_ns()
    signing_key = ec.generate_private_key(ec.SECP256R1())
    key_generation_ms = _elapsed_ms(key_started)
    signed_data = _signed_data(
        ticket_id, encrypted.salt, encrypted.nonce, encrypted.ciphertext
    )
    sign_started = time.perf_counter_ns()
    signature = signing_key.sign(signed_data, ec.ECDSA(hashes.SHA256()))
    sign_ms = _elapsed_ms(sign_started)
    public_key = signing_key.public_key()

    # Verify immediately (defenseâ€‘inâ€‘depth)
    verify_started = time.perf_counter_ns()
    public_key.verify(signature, signed_data, ec.ECDSA(hashes.SHA256()))
    verify_ms = _elapsed_ms(verify_started)

    metrics = {
        "encrypt_ms": encrypt_ms,
        "hash_ms": hash_ms,
        "key_generation_ms": key_generation_ms,
        "sign_ms": sign_ms,
        "verify_ms": verify_ms,
        "payload_bytes": len(plaintext),
    }

    database_path = _database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).isoformat()
    public_key_der = export_public_key(signing_key)

    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.execute("PRAGMA busy_timeout = 5000")
            _ensure_ticket_table(connection)
            connection.execute(
                """
                INSERT INTO encrypted_support_tickets (
                    ticket_id, created_at, title, has_image, salt, nonce, ciphertext,
                    content_sha256, signature, public_key, metrics_json, idempotency_key, content_fingerprint,
                    status, updated_at, owner_user_id, wrapped_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    created_at,
                    request.title,
                    int(image_bytes is not None),
                    encrypted.salt,
                    encrypted.nonce,
                    encrypted.ciphertext,
                    content_hash,
                    signature,
                    public_key_der,
                    json.dumps(metrics, separators=(",", ":")),
                    request.idempotency_key,
                    None,  # placeholder for content_fingerprint â€“ will be populated later
                    "OPEN",
                    created_at,
                    owner_user_id,
                    wrapped_key,
                ),
            )
            connection.commit()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to save the encrypted ticket.") from exc

    source_ip = ip
    common = {"payload_bytes": len(plaintext), "algorithm": "AES-256-GCM"}
    _log_crypto_event(
        database_path, "TICKET_RAISED", source_ip, ticket_id, _elapsed_ms(ticket_started_ns), operations_ms=metrics
    )
    _log_crypto_event(database_path, "TICKET_ENCRYPTED", source_ip, ticket_id, encrypt_ms, **common)
    _log_crypto_event(
        database_path,
        "TICKET_HASHED",
        source_ip,
        ticket_id,
        hash_ms,
        algorithm="SHA-256",
        content_sha256=content_hash,
    )
    _log_crypto_event(
        database_path,
        "TICKET_SIGNED",
        source_ip,
        ticket_id,
        sign_ms,
        algorithm="ECDSA-P256-SHA256",
        key_generation_ms=key_generation_ms,
    )
    _log_crypto_event(
        database_path,
        "TICKET_SIGNATURE_VERIFIED",
        source_ip,
        ticket_id,
        verify_ms,
        algorithm="ECDSA-P256-SHA256",
        verified=True,
    )

    return {
        "ticket_id": ticket_id,
        "title": request.title,
        "created_at": created_at,
        "updated_at": created_at,
        "status": "OPEN",
        "image_filename": image_filename,
        "image_mime": image_mime,
        "image_attached": image_bytes is not None,
        "ciphertext_b64": base64.b64encode(encrypted.ciphertext).decode("ascii"),
        "metrics": metrics,
        "content_sha256": content_hash,
        "signature_b64": base64.b64encode(signature).decode("ascii"),
        "public_key_b64": base64.b64encode(public_key_der).decode("ascii"),
        "encryption_package": {
            "format": "CaissaMinds encrypted support ticket v1",
            "ticket_id": ticket_id,
            "salt_b64": base64.b64encode(encrypted.salt).decode("ascii"),
            "nonce_b64": base64.b64encode(encrypted.nonce).decode("ascii"),
            "ciphertext_b64": base64.b64encode(encrypted.ciphertext).decode("ascii"),
            "content_sha256": content_hash,
            "signature_b64": base64.b64encode(signature).decode("ascii"),
            "public_key_b64": base64.b64encode(public_key_der).decode("ascii"),
        },
    }

@router.post("/admin/tickets", status_code=201)
async def raise_secure_ticket(
    request: TicketCreateRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    return await _create_secure_ticket(request, ip)


@router.get("/admin/tickets/{ticket_id}")
async def get_secure_ticket(
    ticket_id: str,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Return a ticket's encrypted package without decrypting its content.
    The response never includes the plaintext description or image data.
    """
    try:
        canonical_ticket_id = str(UUID(ticket_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found.") from exc

    database_path = _database_path()
    if not database_path.exists():
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            _ensure_ticket_table(connection)
            row = connection.execute(
                """
                SELECT created_at, title, has_image, salt, nonce, ciphertext,
                       content_sha256, signature, public_key, metrics_json, status, updated_at
                FROM encrypted_support_tickets WHERE ticket_id = ?
                """,
                (canonical_ticket_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to read the encrypted ticket.") from exc
    if row is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")

    (
        created_at,
        title,
        has_image,
        salt,
        nonce,
        ciphertext,
        content_hash,
        signature,
        public_key,
        metrics_json,
        status,
        updated_at,
    ) = row
    return {
        "ticket_id": canonical_ticket_id,
        "title": title,
        "created_at": created_at,
        "image_attached": bool(has_image),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "metrics": json.loads(metrics_json),
        "content_sha256": content_hash,
        "signature_b64": base64.b64encode(signature).decode("ascii"),
        "public_key_b64": base64.b64encode(public_key).decode("ascii"),
        "encryption_package": {
            "format": "CaissaMinds encrypted support ticket v1",
            "ticket_id": canonical_ticket_id,
            "salt_b64": base64.b64encode(salt).decode("ascii"),
            "nonce_b64": base64.b64encode(nonce).decode("ascii"),
            "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
            "content_sha256": content_hash,
            "signature_b64": base64.b64encode(signature).decode("ascii"),
            "public_key_b64": base64.b64encode(public_key).decode("ascii"),
        },
        "status": status,
        "updated_at": updated_at,
    }


def _decrypt_ticket_payload(ticket_id: str, owner_user_id: int | None = None):
    database_path = _database_path()
    try:
        canonical_ticket_id = str(UUID(ticket_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found.") from exc
    if not database_path.exists():
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            _ensure_ticket_table(connection)
            row = connection.execute(
                """SELECT ticket_id, created_at, updated_at, status, title, salt, nonce,
                          ciphertext, content_sha256, signature, public_key, metrics_json,
                          owner_user_id, wrapped_key FROM encrypted_support_tickets WHERE ticket_id = ?""",
                (canonical_ticket_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to read the ticket.") from exc
    if row is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if owner_user_id is not None and row["owner_user_id"] != owner_user_id:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if not row["wrapped_key"]:
        raise HTTPException(status_code=409, detail="This legacy ticket uses an older encryption format.")
    try:
        plaintext = decrypt_managed_ticket(row["ciphertext"], canonical_ticket_id, row["nonce"], row["wrapped_key"])
    except (InvalidTag, InvalidSignature, ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail="Ticket decryption or integrity check failed.") from exc
    if sha256_digest(plaintext) != row["content_sha256"]:
        raise HTTPException(status_code=422, detail="Ticket integrity check failed.")
    signed = _signed_data(canonical_ticket_id, row["salt"], row["nonce"], row["ciphertext"])
    try:
        public_key_obj = serialization.load_der_public_key(row["public_key"])
        public_key_obj.verify(row["signature"], signed, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Ticket signature verification failed.") from exc
    try:
        payload = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="Ticket content is invalid.") from exc
    return canonical_ticket_id, row, payload


@router.post("/admin/tickets/{ticket_id}/decrypt")
async def decrypt_secure_ticket(
    ticket_id: str,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Verify a stored ticket signature and decrypt its protected content.
    Returns the plaintext fields and the performance timings for decryption and
    signature verification.
    """
    try:
        canonical_ticket_id = str(UUID(ticket_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found.") from exc

    database_path = _database_path()
    decrypt_started = time.perf_counter_ns()
    try:
        canonical_ticket_id, row, payload = _decrypt_ticket_payload(canonical_ticket_id)
    except HTTPException:
        # Log a failure event for audit purposes.
        _log_crypto_event(
            database_path,
            "TICKET_DECRYPTION_FAILED",
            ip,
            canonical_ticket_id,
            _elapsed_ms(decrypt_started),
            severity="HIGH",
        )
        raise
    decrypt_ms = _elapsed_ms(decrypt_started)

    # Verify signature after decryption â€“ reâ€‘build the signed data.
    verify_started = time.perf_counter_ns()
    signed = _signed_data(canonical_ticket_id, row["salt"], row["nonce"], row["ciphertext"])
    try:
        public_key_obj = serialization.load_der_public_key(row["public_key"])
        public_key_obj.verify(row["signature"], signed, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as exc:
        _log_crypto_event(
            database_path,
            "TICKET_SIGNATURE_INVALID",
            ip,
            canonical_ticket_id,
            _elapsed_ms(verify_started),
            severity="HIGH",
        )
        raise HTTPException(status_code=422, detail="Signature verification failed.") from exc
    verify_ms = _elapsed_ms(verify_started)

    # Record the successful decryption event.
    _log_crypto_event(
        database_path,
        "TICKET_DECRYPTED",
        ip,
        canonical_ticket_id,
        decrypt_ms + verify_ms,
        operations_ms={"decrypt_ms": decrypt_ms, "verify_signature_ms": verify_ms},
        algorithm="AES-256-GCM",
    )

    # Include performance data for the client.
    performance = {
        "decrypt_ms": decrypt_ms,
        "signature_verify_ms": verify_ms,
        "algorithm": "AES-256-GCM",
    }
    # If an image was stored, return it as Base64 (the frontend will render it).
    if payload.get("image_b64"):
        performance["image_attached"] = True
    else:
        performance["image_attached"] = False

    return {
        "title": row["title"],
        "description": payload.get("description"),
        "image_b64": payload.get("image_b64"),
        "image_filename": payload.get("image_filename"),
        "image_mime": payload.get("image_mime"),
        "messages": payload.get("messages", []),
        "status": row["status"],
        "updated_at": row["updated_at"],
        "performance": performance,
    }

@router.get("/admin/crypto/tickets")
async def list_secure_tickets(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Return a list of encrypted tickets metadata without decrypting any content."""
    database_path = _database_path()
    if not database_path.exists():
        return {"tickets": [], "count": 0}
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            _ensure_ticket_table(connection)
            rows = connection.execute(
                """
                SELECT ticket_id, created_at, updated_at, status, title, has_image, ciphertext, metrics_json
                FROM encrypted_support_tickets
                WHERE wrapped_key IS NOT NULL
                ORDER BY created_at DESC
                """
            ).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to retrieve tickets.") from exc

    results = []
    for r in rows:
        ct = r["ciphertext"] or b""
        fp = sha256_digest(ct)[:12]  # first 12 hex chars of SHA-256 of ciphertext
        results.append({
            "id": r["ticket_id"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "status": r["status"],
            "title": r["title"],
            "has_image": bool(r["has_image"]),
            "encryption_status": "ENCRYPTED",
            "algorithm": "AES-256-GCM",
            "size_bytes": len(ct),
            "ciphertext_fingerprint": fp,
        })
    return {"tickets": results, "count": len(results)}


@router.patch("/admin/tickets/{ticket_id}/status")
async def update_ticket_status(
    ticket_id: str,
    request: TicketStatusRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    try:
        canonical_ticket_id = str(UUID(ticket_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found.") from exc
    updated_at = datetime.now(timezone.utc).isoformat()
    database_path = _database_path()
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            _ensure_ticket_table(connection)
            cursor = connection.execute(
                "UPDATE encrypted_support_tickets SET status = ?, updated_at = ? WHERE ticket_id = ?",
                (request.status, updated_at, canonical_ticket_id),
            )
            connection.commit()
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Ticket not found.")
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to update ticket status.") from exc
    _log_crypto_event(database_path, "TICKET_STATUS_UPDATED", ip, canonical_ticket_id, 0, status=request.status)
    return {"ticket_id": canonical_ticket_id, "status": request.status, "updated_at": updated_at}


@router.post("/admin/tickets/{ticket_id}/reply")
async def reply_to_ticket(
    ticket_id: str,
    request: TicketReplyRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    operation_started = time.perf_counter_ns()
    canonical_ticket_id, row, payload = _decrypt_ticket_payload(ticket_id)
    replied_at = datetime.now(timezone.utc).isoformat()
    reply = {"author": "support", "message": request.message, "created_at": replied_at}
    messages = payload.get("messages", [])
    messages.append(reply)
    payload["messages"] = messages
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    encrypt_started = time.perf_counter_ns()
    salt, nonce, ciphertext, wrapped_key = encrypt_managed_ticket(plaintext, canonical_ticket_id)
    encrypted = type("ManagedCiphertext", (), {"salt": salt, "nonce": nonce, "ciphertext": ciphertext})()
    encrypt_ms = _elapsed_ms(encrypt_started)
    content_hash = sha256_digest(plaintext)
    sign_started = time.perf_counter_ns()
    signing_key = ec.generate_private_key(ec.SECP256R1())
    signed = _signed_data(canonical_ticket_id, encrypted.salt, encrypted.nonce, encrypted.ciphertext)
    signature = signing_key.sign(signed, ec.ECDSA(hashes.SHA256()))
    public_key_der = export_public_key(signing_key)
    signature_ms = _elapsed_ms(sign_started)
    updated_at = replied_at
    status = "OPEN"
    metrics = json.loads(row["metrics_json"])
    metrics["last_reply_encrypt_ms"] = encrypt_ms
    metrics["last_reply_signature_ms"] = signature_ms
    database_started = time.perf_counter_ns()
    try:
        with closing(sqlite3.connect(_database_path(), timeout=5)) as connection:
            connection.execute(
                """UPDATE encrypted_support_tickets
                   SET salt = ?, nonce = ?, ciphertext = ?, content_sha256 = ?, signature = ?,
                       public_key = ?, metrics_json = ?, status = ?, updated_at = ?, wrapped_key = ?
                   WHERE ticket_id = ?""",
                (
                    encrypted.salt, encrypted.nonce, encrypted.ciphertext, content_hash,
                    signature, public_key_der, json.dumps(metrics, separators=(",", ":")),
                    status, updated_at, wrapped_key, canonical_ticket_id,
                ),
            )
            connection.commit()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to save the encrypted reply.") from exc
    database_write_ms = _elapsed_ms(database_started)
    operation_ms = _elapsed_ms(operation_started)
    _log_crypto_event(
        _database_path(), "TICKET_SUPPORT_REPLIED", ip, canonical_ticket_id,
        operation_ms,
        reply_count=len(messages),
        status=status,
        encrypt_ms=encrypt_ms,
        signature_ms=signature_ms,
        database_write_ms=database_write_ms,
        payload_bytes=len(plaintext),
    )
    return {"ticket_id": canonical_ticket_id, "status": status, "updated_at": updated_at, "reply": reply}

