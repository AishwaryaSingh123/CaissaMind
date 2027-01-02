# Wave 2 Design Note — Security Hardening (TOTP 2FA, Firewall, Off-Loop Auth)

- **Branch:** `wave2/security-hardening` (from `origin/main` `c8b07a8`)
- **Goal:** Add Google Authenticator–compatible **TOTP 2FA** (RFC 6238) + single-use hashed backup codes + brute-force lockout to the isolated Admin Panel, harden `X-Forwarded-For` spoofing and fail-open behavior in both firewalls, and add non-blocking off-loop password hashing with optional `Argon2id`.

## Components

1. **RFC 6238 TOTP & Lockout (`security/admin_panel/totp.py`)**
   - Pure-stdlib HMAC-SHA1 6-digit TOTP (30s step, ±1 skew tolerance, constant-time `hmac.compare_digest`, replay-step tracking rejecting reused codes in the same window).
   - `otpauth://totp/...` provisioning URI helper for Google Authenticator / Authy.
   - SHA-256-hashed single-use backup codes (`verify_and_consume_backup_code`).
   - Per-IP brute-force login lockout (`ADMIN_MAX_LOGIN_ATTEMPTS`, default `5`; `ADMIN_LOCKOUT_SECONDS`, default `300`, returning HTTP `429`).

2. **Admin Panel 2FA Wiring (`security/admin_panel/main.py`, `security/admin_panel/auth.py`)**
   - Behind **`ADMIN_TOTP_ENABLED=false`** (default `false` for backward compatibility).
   - When `true`, `POST /admin/login` requires a valid `totp_code` or unused `backup_code` (`401` on missing/invalid/expired/replayed).
   - `GET /admin/totp/setup` (IP whitelist + admin JWT) returns the provisioning URI for enrollment.
   - `get_client_ip()` trusts `X-Forwarded-For` **only** when `request.client.host` is listed in `TRUSTED_PROXIES`.

3. **Backend Firewall Hardening (`backend/main.py`)**
   - Extracts `client_ip` using `TRUSTED_PROXIES` (prevents `X-Forwarded-For` ban bypass spoofing).
   - Logs firewall lookup errors loudly and supports `FIREWALL_FAIL_CLOSED=true` (returns `503` on lookup failure instead of silently allowing requests).

4. **Non-Blocking Password Hashing (`backend/services/auth_service.py`)**
   - `async_hash_password()` / `async_verify_password()` run CPU-bound hashing off the event loop via `asyncio.to_thread()`.
   - `async_hash_password()` / `async_verify_password()` run CPU-bound hashing off the event loop via `asyncio.to_thread()` (keeping `pbkdf2_sha256` compatible until `argon2-cffi` is added).

5. **CI (`ci-wave2.yml`)**
   - Dedicated workflow verifying TOTP enrollment/valid/expired/replayed/backup-code flows, brute-force `429` lockout, `X-Forwarded-For` anti-spoofing, `FIREWALL_FAIL_CLOSED=true` (`503`), and full Phase 9 security tests.
