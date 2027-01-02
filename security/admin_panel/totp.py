"""
RFC 6238 TOTP 2FA, backup codes, and login brute-force lockout (stdlib only).

TECHNICAL: Implements HMAC-SHA1 6-digit TOTP with 30-second steps, constant-time
comparison, replay-window rejection, SHA-256-hashed single-use backup codes, and
per-IP failed-login lockout. Zero external dependencies — compatible with Google
Authenticator, Authy, and pyotp.

Wave: 2 | Security hardening
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time
import urllib.parse

_STEP_SECONDS = 30
_DIGITS = 6
_lock = threading.Lock()

# Replay protection: key=(secret_sha256_prefix, time_step)
_used_steps: dict[str, int] = {}

# Per-IP failed-login tracking
_failed_attempts: dict[str, list[float]] = {}
_locked_until: dict[str, float] = {}


def reset_totp_state_for_tests() -> None:
    with _lock:
        _used_steps.clear()
        _failed_attempts.clear()
        _locked_until.clear()


def generate_totp_secret(num_bytes: int = 20) -> str:
    """Generates a random base32-encoded TOTP secret (no padding)."""
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii").rstrip("=")


def build_otpauth_uri(secret: str, account: str, issuer: str = "CaissaMinds-Admin") -> str:
    label = urllib.parse.quote(f"{issuer}:{account}")
    iss = urllib.parse.quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={iss}&algorithm=SHA1&digits={_DIGITS}&period={_STEP_SECONDS}"


def _decode_base32_secret(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    padding = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * padding), casefold=True)


def compute_totp(secret: str, *, timestamp: float | None = None) -> str:
    """Computes the RFC 6238 6-digit TOTP code for the given timestamp."""
    ts = time.time() if timestamp is None else float(timestamp)
    counter = int(ts // _STEP_SECONDS)
    key = _decode_base32_secret(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**_DIGITS)
    return f"{code_int:0{_DIGITS}d}"


def verify_totp(
    secret: str,
    code: str | None,
    *,
    timestamp: float | None = None,
    skew_steps: int = 1,
    prevent_replay: bool = True,
) -> bool:
    """Verifies a 6-digit TOTP code with constant-time compare & replay prevention."""
    if not secret or not code:
        return False
    candidate = code.strip()
    if len(candidate) != _DIGITS or not candidate.isdigit():
        return False

    ts = time.time() if timestamp is None else float(timestamp)
    current_step = int(ts // _STEP_SECONDS)
    secret_tag = hashlib.sha256(secret.encode("utf-8")).hexdigest()[:16]

    matched_step: int | None = None
    for delta in range(-skew_steps, skew_steps + 1):
        step = current_step + delta
        expected = compute_totp(secret, timestamp=step * _STEP_SECONDS)
        if hmac.compare_digest(candidate, expected):
            matched_step = step
            break

    if matched_step is None:
        return False

    if prevent_replay:
        with _lock:
            last_step = _used_steps.get(secret_tag)
            if last_step is not None and matched_step <= last_step:
                return False
            _used_steps[secret_tag] = matched_step

    return True


def hash_backup_code(code: str) -> str:
    normalized = code.strip().lower().replace("-", "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_and_consume_backup_code(code: str | None, hashed_codes: set[str]) -> bool:
    """Constant-time check against a set of SHA-256-hashed backup codes; removes on hit."""
    if not code or not hashed_codes:
        return False
    candidate_hash = hash_backup_code(code)
    for stored in list(hashed_codes):
        if hmac.compare_digest(candidate_hash, stored):
            hashed_codes.discard(stored)
            return True
    return False


def check_login_lockout(ip: str, *, now: float | None = None) -> int:
    """Returns remaining lockout seconds (>0 if locked, 0 if allowed)."""
    ts = time.monotonic() if now is None else now
    with _lock:
        until = _locked_until.get(ip, 0.0)
        if until > ts:
            return int(until - ts) + 1
        if ip in _locked_until:
            del _locked_until[ip]
        return 0


def record_failed_login(
    ip: str,
    *,
    max_attempts: int = 5,
    window_seconds: float = 300.0,
    lockout_seconds: float = 300.0,
    now: float | None = None,
) -> bool:
    """Records a failed attempt; returns True if the IP is now locked out."""
    ts = time.monotonic() if now is None else now
    with _lock:
        history = [t for t in _failed_attempts.get(ip, []) if ts - t <= window_seconds]
        history.append(ts)
        _failed_attempts[ip] = history
        if len(history) >= max_attempts:
            _locked_until[ip] = ts + lockout_seconds
            _failed_attempts[ip] = []
            return True
        return False


def clear_failed_logins(ip: str) -> None:
    with _lock:
        _failed_attempts.pop(ip, None)
        _locked_until.pop(ip, None)
