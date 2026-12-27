"""Measured cryptographic performance reports for the original admin panel."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import statistics
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from security.admin_panel.auth import require_admin_auth, require_ip_whitelist
from security.anomaly.anomaly_logger import AnomalyLogger

router = APIRouter()
SAMPLE_COUNT = 15
PAYLOAD_SIZES = (32, 1024, 16384, 65536)
MAX_SAMPLE_BYTES = 65536


class BenchmarkRequest(BaseModel):
    ticket_id: str = Field(min_length=36, max_length=36)


def _report_db_path() -> Path:
    return Path(os.getenv("SECURITY_DB_PATH", "./data/security_events.sqlite"))


def _ensure_report_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS crypto_performance_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            report_json TEXT NOT NULL
        )
        """
    )


def _median_ms(operation, sample_count: int = SAMPLE_COUNT) -> float:
    operation()
    timings: list[float] = []
    for _ in range(sample_count):
        started = time.perf_counter_ns()
        operation()
        timings.append((time.perf_counter_ns() - started) / 1_000_000)
    return round(statistics.median(timings), 6)


def _payload_for_size(sample: bytes, size: int) -> bytes:
    repeated = (sample * ((size // len(sample)) + 1))[:size]
    return repeated


def measure_crypto_performance_bytes(sample: bytes) -> dict:
    """Measure AES-GCM, SHA-256, and ECDSA against encrypted ticket bytes."""
    if not sample:
        raise ValueError("Benchmark sample must not be empty.")
    total_sample_bytes = len(sample)
    sampled_bytes = min(total_sample_bytes, MAX_SAMPLE_BYTES)
    if total_sample_bytes > MAX_SAMPLE_BYTES:
        # Keep measurements bounded but use bytes from the stored ciphertext.
        sample = sample[:MAX_SAMPLE_BYTES]

    key_generation_start = time.perf_counter_ns()
    signing_key = ec.generate_private_key(ec.SECP256R1())
    key_generation_ms = round(
        (time.perf_counter_ns() - key_generation_start) / 1_000_000,
        6,
    )
    aes = AESGCM(os.urandom(32))
    payload_sizes = sorted({min(max(len(sample), 32), MAX_SAMPLE_BYTES), *PAYLOAD_SIZES})
    results: list[dict[str, float | int]] = []

    for size in payload_sizes:
        payload = _payload_for_size(sample, size)

        def encrypt() -> bytes:
            nonce = os.urandom(12)
            return aes.encrypt(nonce, payload, None)

        first_nonce = os.urandom(12)
        first_ciphertext = aes.encrypt(first_nonce, payload, None)
        encrypt_ms = _median_ms(encrypt)

        def decrypt() -> bytes:
            return aes.decrypt(first_nonce, first_ciphertext, None)

        decrypt_ms = _median_ms(decrypt)
        hash_ms = _median_ms(lambda: hashlib.sha256(payload).digest())
        signature = signing_key.sign(payload, ec.ECDSA(hashes.SHA256()))
        sign_ms = _median_ms(
            lambda: signing_key.sign(payload, ec.ECDSA(hashes.SHA256()))
        )

        def verify() -> None:
            signing_key.public_key().verify(
                signature,
                payload,
                ec.ECDSA(hashes.SHA256()),
            )

        verify_ms = _median_ms(verify)
        payload_mib = size / (1024 * 1024)
        results.append(
            {
                "bytes": size,
                "encrypt_ms": encrypt_ms,
                "decrypt_ms": decrypt_ms,
                "hash_ms": hash_ms,
                "sign_ms": sign_ms,
                "verify_ms": verify_ms,
                "encrypt_mib_s": round(payload_mib / (encrypt_ms / 1000), 3)
                if encrypt_ms
                else 0,
                "decrypt_mib_s": round(payload_mib / (decrypt_ms / 1000), 3)
                if decrypt_ms
                else 0,
                "samples": SAMPLE_COUNT,
            }
        )

    return {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "sample_bytes": len(sample),
        "sample_kind": "stored encrypted ticket ciphertext",
        "sampled_bytes": sampled_bytes,
        "sample_note": "Measurements use the first 64 KiB of ciphertext." if total_sample_bytes > MAX_SAMPLE_BYTES else None,
        "key_generation_ms": key_generation_ms,
        "algorithms": {
            "encryption": "AES-256-GCM",
            "hash": "SHA-256",
            "signature": "ECDSA P-256 / SHA-256",
        },
        "timing_method": f"Median of {SAMPLE_COUNT} operations per input size after one warm-up.",
        "results": results,
    }


@router.post("/admin/crypto/performance")
async def run_performance_report(
    request: BenchmarkRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Measure algorithms using the stored ciphertext for an encrypted ticket."""
    ticket_db_path = Path(os.getenv("SECURITY_TICKETS_DB_PATH", os.getenv("SECURITY_DB_PATH", "./data/security_events.sqlite")))
    if not ticket_db_path.exists():
        raise HTTPException(status_code=404, detail="Encrypted ticket not found.")
    try:
        with closing(sqlite3.connect(ticket_db_path, timeout=5)) as connection:
            row = connection.execute(
                "SELECT ciphertext FROM encrypted_support_tickets WHERE ticket_id = ?",
                (request.ticket_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to retrieve encrypted ticket.") from exc
    if not row:
        raise HTTPException(status_code=404, detail="Encrypted ticket not found.")
    try:
        report = measure_crypto_performance_bytes(bytes(row[0]))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    report["ticket_id"] = request.ticket_id

    database_path = _report_db_path()
    if database_path.parent != Path("."):
        database_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.execute("PRAGMA busy_timeout = 5000")
            _ensure_report_table(connection)
            cursor = connection.execute(
                "INSERT INTO crypto_performance_reports (created_at, report_json) VALUES (?, ?)",
                (
                    report["measured_at"],
                    json.dumps(report, separators=(",", ":")),
                ),
            )
            connection.commit()
            report["report_id"] = cursor.lastrowid
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to save the performance report.") from exc

    operations = [
        {
            "payload_bytes": row["bytes"],
            "operation": operation,
            "performance_ms": row[field],
        }
        for row in report["results"]
        for operation, field in (
            ("encrypt", "encrypt_ms"),
            ("decrypt", "decrypt_ms"),
            ("hash", "hash_ms"),
            ("sign", "sign_ms"),
            ("verify_signature", "verify_ms"),
        )
    ]
    AnomalyLogger(db_path=str(database_path)).log_event(
        event_type="CRYPTO_PERFORMANCE_REPORT",
        source_ip=ip,
        severity="LOW",
        destination="/admin/crypto/performance",
        details={
            "report_id": report["report_id"],
            "ticket_id": request.ticket_id,
            "algorithms": report["algorithms"],
            "timing_method": report["timing_method"],
            "key_generation_ms": report["key_generation_ms"],
            "operations": operations,
        },
    )

    return {"report": report}


@router.get("/admin/crypto/performance")
async def list_performance_reports(
    limit: int = Query(default=10, ge=1, le=50),
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Return saved algorithm performance reports, newest first."""
    database_path = _report_db_path()
    if not database_path.exists():
        return {"reports": []}
    try:
        with closing(sqlite3.connect(database_path, timeout=5)) as connection:
            connection.execute("PRAGMA busy_timeout = 5000")
            _ensure_report_table(connection)
            rows = connection.execute(
                """SELECT id, created_at, report_json
                   FROM crypto_performance_reports
                   ORDER BY id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Unable to read performance reports.") from exc

    return {
        "reports": [
            {"report_id": report_id, "created_at": created_at, **json.loads(report_json)}
            for report_id, created_at, report_json in rows
        ]
    }
