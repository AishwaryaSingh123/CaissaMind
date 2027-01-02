"""Wave 2 tests: RFC 6238 TOTP 2FA, replay rejection, backup codes, lockout, firewall hardening."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.services.auth_service import async_hash_password, async_verify_password
from security.admin_panel import auth, main as admin_main
from security.admin_panel.totp import (
    build_otpauth_uri,
    compute_totp,
    generate_totp_secret,
    hash_backup_code,
    reset_totp_state_for_tests,
    verify_totp,
)


@pytest.fixture(autouse=True)
def _reset_wave2_state():
    reset_totp_state_for_tests()
    admin_main._runtime_backup_hashes = None
    orig_wl = auth.IP_WHITELIST[:]
    if "testclient" not in auth.IP_WHITELIST:
        auth.IP_WHITELIST.append("testclient")
    yield
    auth.IP_WHITELIST[:] = orig_wl
    admin_main._runtime_backup_hashes = None
    reset_totp_state_for_tests()


def test_totp_valid_wrong_expired_and_replay_rejected():
    secret = generate_totp_secret()
    now = 1_700_000_000.0
    valid = compute_totp(secret, timestamp=now)
    assert verify_totp(secret, valid, timestamp=now) is True
    # Same step replay must be rejected
    assert verify_totp(secret, valid, timestamp=now) is False
    # Expired (5 minutes old)
    old_code = compute_totp(secret, timestamp=now - 300.0)
    assert verify_totp(secret, old_code, timestamp=now) is False
    # Wrong format
    assert verify_totp(secret, "abcdef", timestamp=now) is False
    uri = build_otpauth_uri(secret, "admin")
    assert uri.startswith("otpauth://totp/") and f"secret={secret}" in uri


def test_admin_login_totp_backup_code_and_setup_endpoint(monkeypatch):
    secret = generate_totp_secret()
    backup_plain = "ABCD-1234"
    monkeypatch.setenv("ADMIN_TOTP_ENABLED", "true")
    monkeypatch.setenv("ADMIN_TOTP_SECRET", secret)
    monkeypatch.setenv("ADMIN_BACKUP_CODES_SHA256", hash_backup_code(backup_plain))

    client = TestClient(admin_main.app)

    # Missing TOTP code -> 401
    r_missing = client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD},
    )
    assert r_missing.status_code == 401

    # Valid TOTP code -> 200
    code = compute_totp(secret)
    r_ok = client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD, "totp_code": code},
    )
    assert r_ok.status_code == 200
    token = r_ok.json()["access_token"]

    # Replayed TOTP code in same 30s window -> 401
    r_replay = client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD, "totp_code": code},
    )
    assert r_replay.status_code == 401

    # Backup code works once, rejected second time
    r_backup_ok = client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD, "backup_code": backup_plain},
    )
    assert r_backup_ok.status_code == 200
    r_backup_reuse = client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD, "backup_code": backup_plain},
    )
    assert r_backup_reuse.status_code == 401

    # Protected setup endpoint returns otpauth URI
    r_setup = client.get("/admin/totp/setup", headers={"Authorization": f"Bearer {token}"})
    assert r_setup.status_code == 200
    assert r_setup.json()["otpauth_uri"].startswith("otpauth://totp/")


def test_admin_login_locks_out_after_max_failures(monkeypatch):
    monkeypatch.setenv("ADMIN_TOTP_ENABLED", "false")
    monkeypatch.setenv("ADMIN_MAX_LOGIN_ATTEMPTS", "3")
    monkeypatch.setenv("ADMIN_LOCKOUT_SECONDS", "60")
    client = TestClient(admin_main.app)

    assert client.post("/admin/login", json={"username": "admin", "password": "bad"}).status_code == 401
    assert client.post("/admin/login", json={"username": "admin", "password": "bad"}).status_code == 401
    assert client.post("/admin/login", json={"username": "admin", "password": "bad"}).status_code == 429
    # Even valid password stays locked out during lockout window
    assert client.post(
        "/admin/login",
        json={"username": auth.ADMIN_USERNAME, "password": auth.ADMIN_PASSWORD},
    ).status_code == 429


def test_backend_firewall_ignores_spoofed_xff_and_supports_fail_closed(monkeypatch):
    app = create_app()
    client = TestClient(app)

    # Without TRUSTED_PROXIES, spoofed X-Forwarded-For is ignored
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    monkeypatch.setenv("FIREWALL_FAIL_CLOSED", "true")
    with patch("security.database.banned_ips.BannedIPStore.is_banned", side_effect=RuntimeError("db down")):
        res = client.get("/health", headers={"X-Forwarded-For": "203.0.113.55"})
    assert res.status_code == 503

    # With fail-closed off, logs error and allows request
    monkeypatch.setenv("FIREWALL_FAIL_CLOSED", "false")
    with patch("security.database.banned_ips.BannedIPStore.is_banned", side_effect=RuntimeError("db down")):
        res_open = client.get("/health")
    assert res_open.status_code == 200


def test_admin_get_client_ip_respects_trusted_proxies(monkeypatch):
    from types import SimpleNamespace

    fake_req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.5"},
    )
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    assert auth.get_client_ip(fake_req) == "10.0.0.5"

    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.5")
    assert auth.get_client_ip(fake_req) == "203.0.113.9"


def test_async_password_hashing_off_event_loop():
    hashed = asyncio.run(async_hash_password("Wave2StrongPass!99"))
    assert asyncio.run(async_verify_password("Wave2StrongPass!99", hashed)) is True
    assert asyncio.run(async_verify_password("wrong", hashed)) is False
