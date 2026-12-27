"""Mounted ciphertext relay and web entry point for the Solo Crypto Lab."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from security.complete.crypto_core import (
    benchmark_aes_gcm,
    measure_cipher_metrics,
)

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
DEFAULT_DB_PATH = PACKAGE_DIR / "data" / "crypto_lab.sqlite3"
MAX_CLOCK_SKEW_MS = 5 * 60 * 1000
MAX_CIPHERTEXT_CHARS = 5_600_000


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def signed_fields(envelope: dict) -> dict:
    return {key: value for key, value in envelope.items() if key != "signature"}


class EncryptedEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    sender_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    sequence: int = Field(ge=1, le=2**53 - 1)
    timestamp_ms: int = Field(ge=1)
    nonce: str = Field(min_length=16, max_length=64, pattern=r"^[A-Fa-f0-9]+$")
    kind: Literal["text", "image", "move"]
    salt: str = Field(min_length=20, max_length=32)
    iv: str = Field(min_length=16, max_length=24)
    ciphertext: str = Field(min_length=24, max_length=MAX_CIPHERTEXT_CHARS)
    filename: str = Field(default="", max_length=180)
    mime_type: str = Field(default="application/octet-stream", max_length=120)
    public_key: str = Field(min_length=80, max_length=400)
    signature: str = Field(min_length=60, max_length=200)

    @field_validator("filename")
    @classmethod
    def filename_must_be_a_basename(cls, value: str) -> str:
        if value and (Path(value).name != value or "\x00" in value):
            raise ValueError("Filename must not contain a path.")
        return value


def _decode_b64(value: str, field_name: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, f"{field_name} must be valid Base64.") from exc


def _ensure_database(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sender_keys (
                sender_id TEXT PRIMARY KEY,
                public_key TEXT NOT NULL,
                registered_at_ms INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS encrypted_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                nonce TEXT NOT NULL,
                timestamp_ms INTEGER NOT NULL,
                kind TEXT NOT NULL,
                envelope_json TEXT NOT NULL,
                UNIQUE(room_id, sender_id, sequence),
                UNIQUE(room_id, nonce)
            );
            """
        )
        connection.commit()


def create_app(
    db_path: Path | str | None = None,
    *,
    protect_routes: bool = False,
) -> FastAPI:
    database_path = Path(db_path) if db_path else DEFAULT_DB_PATH
    _ensure_database(database_path)

    route_dependencies = []
    if protect_routes:
        from security.admin_panel.auth import require_ip_whitelist
        from fastapi import Depends

        route_dependencies.append(Depends(require_ip_whitelist))

    app = FastAPI(
        title="CaissaMinds Solo Crypto Lab",
        version="1.0.0",
        dependencies=route_dependencies,
    )
    app.state.database_path = database_path

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/user.html")

    @app.get("/user.html", include_in_schema=False)
    async def user_page() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Content-Security-Policy": "default-src 'self' blob: data:;"},
        )

    @app.get("/admin.html", include_in_schema=False)
    async def admin_page() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Content-Security-Policy": "default-src 'self' blob: data:;"},
        )

    @app.get("/app.js", include_in_schema=False)
    async def javascript() -> FileResponse:
        return FileResponse(STATIC_DIR / "app.js", media_type="text/javascript")

    @app.get("/styles.css", include_in_schema=False)
    async def stylesheet() -> FileResponse:
        return FileResponse(STATIC_DIR / "styles.css", media_type="text/css")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ready", "storage": "ciphertext-only"}

    @app.get("/api/messages")
    async def list_messages(
        room_id: str = Query(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict:
        with closing(sqlite3.connect(database_path)) as connection:
            rows = connection.execute(
                """SELECT id, envelope_json FROM encrypted_messages
                   WHERE room_id = ? ORDER BY id DESC LIMIT ?""",
                (room_id, limit),
            ).fetchall()
        return {
            "messages": [
                {"id": row_id, **json.loads(envelope_json)}
                for row_id, envelope_json in reversed(rows)
            ]
        }

    @app.post("/api/messages", status_code=201)
    async def store_message(envelope: EncryptedEnvelope) -> dict:
        packet = envelope.model_dump()
        now_ms = int(time.time() * 1000)
        if abs(now_ms - packet["timestamp_ms"]) > MAX_CLOCK_SKEW_MS:
            raise HTTPException(400, "Packet timestamp is outside the allowed freshness window.")

        salt = _decode_b64(packet["salt"], "salt")
        iv = _decode_b64(packet["iv"], "iv")
        ciphertext = _decode_b64(packet["ciphertext"], "ciphertext")
        public_key_der = _decode_b64(packet["public_key"], "public_key")
        signature = _decode_b64(packet["signature"], "signature")
        if len(salt) != 16 or len(iv) != 12 or len(ciphertext) < 16:
            raise HTTPException(422, "Invalid AES-GCM salt, IV, or ciphertext length.")
        try:
            public_key = serialization.load_der_public_key(public_key_der)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "Invalid ECDSA public key.") from exc
        if not isinstance(public_key, ec.EllipticCurvePublicKey) or not isinstance(
            public_key.curve, ec.SECP256R1
        ):
            raise HTTPException(422, "A P-256 ECDSA public key is required.")

        try:
            # Browser WebCrypto returns IEEE-P1363 r||s; cryptography verifies DER.
            if len(signature) != 64:
                raise ValueError("ECDSA signature must be 64 bytes.")
            r = int.from_bytes(signature[:32], "big")
            s = int.from_bytes(signature[32:], "big")
            from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

            signature_started_ns = time.perf_counter_ns()
            public_key.verify(
                encode_dss_signature(r, s),
                canonical_json(signed_fields(packet)),
                ec.ECDSA(hashes.SHA256()),
            )
            signature_verify_ms = (time.perf_counter_ns() - signature_started_ns) / 1_000_000
        except (InvalidSignature, ValueError) as exc:
            raise HTTPException(401, "Packet signature is invalid.") from exc

        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("BEGIN IMMEDIATE")
            registered = connection.execute(
                "SELECT public_key FROM sender_keys WHERE sender_id = ?",
                (packet["sender_id"],),
            ).fetchone()
            if registered and registered[0] != packet["public_key"]:
                connection.rollback()
                raise HTTPException(409, "Sender key changed; create a new browser session.")

            latest = connection.execute(
                """SELECT MAX(sequence) FROM encrypted_messages
                   WHERE room_id = ? AND sender_id = ?""",
                (packet["room_id"], packet["sender_id"]),
            ).fetchone()[0]
            if latest is not None and packet["sequence"] <= latest:
                connection.rollback()
                raise HTTPException(409, "Duplicate or out-of-order sequence; replay rejected.")

            try:
                connection.execute(
                    """INSERT OR IGNORE INTO sender_keys
                       (sender_id, public_key, registered_at_ms) VALUES (?, ?, ?)""",
                    (packet["sender_id"], packet["public_key"], now_ms),
                )
                cursor = connection.execute(
                    """INSERT INTO encrypted_messages
                       (room_id, sender_id, sequence, nonce, timestamp_ms, kind, envelope_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        packet["room_id"],
                        packet["sender_id"],
                        packet["sequence"],
                        packet["nonce"],
                        packet["timestamp_ms"],
                        packet["kind"],
                        json.dumps(packet, separators=(",", ":"), ensure_ascii=False),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise HTTPException(409, "Duplicate packet nonce or sequence; replay rejected.") from exc
            connection.commit()
        return {
            "stored": True,
            "message_id": cursor.lastrowid,
            "signature_verified": True,
            "signature_verify_ms": round(signature_verify_ms, 6),
        }

    @app.post("/api/metrics")
    async def cipher_metrics(payload: dict) -> dict:
        sample = payload.get("sample")
        if not isinstance(sample, str) or not sample.strip() or len(sample) > 4000:
            raise HTTPException(422, "Sample must contain 1 to 4000 characters.")
        return measure_cipher_metrics(sample)

    @app.get("/api/benchmark")
    async def benchmark() -> dict:
        return {"results": benchmark_aes_gcm()}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "security.complete.app:app",
        host=os.getenv("CRYPTO_LAB_HOST", "127.0.0.1"),
        port=int(os.getenv("CRYPTO_LAB_PORT", "8765")),
        reload=False,
    )
