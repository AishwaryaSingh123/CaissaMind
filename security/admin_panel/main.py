"""
TECHNICAL: Separate FastAPI application for the admin security panel.
           Runs on port 9000 — completely isolated from the main
           CaissaMinds application on port 8000. Zero imports from
           /backend/. Includes health check, password login, and
           all admin routers (logs, banned, metrics, forensics, and crypto tickets).
           ISL coverage: Topic 5 (Web App Security — Admin Panel).
PLAIN ENGLISH: The admin dashboard website. It runs on a different
               port (9000) and is completely separate from the chess
               app. Only whitelisted IPs can access it, and you need
               the admin password to log in.
Phase: 9 | Sprint: 9-1
"""
import os
import logging
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from security.admin_panel.auth import (
    ADMIN_USERNAME, ADMIN_PASSWORD,
    create_admin_token, require_ip_whitelist,
    require_admin_auth
)
from security.admin_panel.totp import (
    build_otpauth_uri,
    check_login_lockout,
    clear_failed_logins,
    record_failed_login,
    verify_and_consume_backup_code,
    verify_totp,
)
from security.admin_panel.routers import logs, banned, metrics, forensics
from security.admin_panel.routers import crypto_performance, crypto_tickets, simulations
from security.anomaly.anomaly_logger import AnomalyLogger
from security.database.banned_ips import BannedIPStore
from security.database.banned_users import BannedUserStore

logger = logging.getLogger("caissaminds.security.admin")

# Create FastAPI app — separate from main app
app = FastAPI(
    title="CaissaMinds Admin Panel",
    description="Security administration panel — isolated from main app",
    version="1.0.0",
    docs_url="/admin/docs",
    redoc_url="/admin/redoc"
)

# CORS — explicit origin only; never wildcard with credentials
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ADMIN_CORS_ORIGINS", "http://localhost:9000,http://127.0.0.1:9000,http://localhost:9001,http://127.0.0.1:9001").split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Security headers middleware
@app.middleware("http")
async def security_headers(request: Request, call_next):
    """
    TECHNICAL: Adds HTTP security headers to all admin panel responses.
    Phase: 9-security
    """
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )
    return response

# Initialise shared instances
_anomaly_logger = AnomalyLogger()
_ip_store = BannedIPStore()
_user_store = BannedUserStore()

# Wire up routers with shared instances
logs.set_anomaly_logger(_anomaly_logger)
banned.set_stores(_ip_store, _user_store)

# Include routers
app.include_router(logs.router, tags=["Logs"])
app.include_router(banned.router, tags=["Banned"])
app.include_router(metrics.router, tags=["Metrics"])
app.include_router(forensics.router, tags=["Forensics"])
app.include_router(crypto_performance.router, tags=["Crypto Performance"])
app.include_router(crypto_tickets.router, tags=["Secure Tickets"])
app.include_router(simulations.router, tags=["Simulations"])

# Mount admin UI static files
admin_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "admin"))
if os.path.exists(admin_dir):
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import RedirectResponse
    app.mount("/ui", StaticFiles(directory=admin_dir, html=True), name="admin_ui")

    @app.get("/")
    async def admin_root():
        return RedirectResponse(url="/ui/dashboard.html")

# --- Request Models ---

class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str | None = None
    backup_code: str | None = None


def _totp_enabled() -> bool:
    return os.getenv("ADMIN_TOTP_ENABLED", "false").strip().lower() == "true"


def _load_backup_code_hashes() -> set[str]:
    raw = os.getenv("ADMIN_BACKUP_CODES_SHA256", "")
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


_runtime_backup_hashes: set[str] | None = None


def _get_backup_hashes() -> set[str]:
    global _runtime_backup_hashes
    env_hashes = _load_backup_code_hashes()
    if _runtime_backup_hashes is None:
        _runtime_backup_hashes = set(env_hashes)
    return _runtime_backup_hashes


# --- Core Endpoints ---

@app.get("/admin/health")
async def health_check():
    """
    TECHNICAL: Health check endpoint — no auth required.
               Returns service status and timestamp.
    PLAIN ENGLISH: Checks if the admin panel is running.

    """
    return {
        "status": "healthy",
        "service": "CaissaMinds Admin Panel",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "port": int(os.getenv("ADMIN_PORT", "9000"))
    }


@app.post("/admin/login")
async def admin_login(
    req: LoginRequest,
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Authenticates admin with username + password.
               Returns JWT token on success.
               Fires security event on failed attempt.
    PLAIN ENGLISH: Logs you in to the admin panel after checking
                   your password.
    Phase: 9 | Sprint: 9-1
    """
    # Brute-force lockout check
    lock_remaining = check_login_lockout(ip)
    if lock_remaining > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed login attempts. Try again in {lock_remaining}s.",
        )

    max_attempts = int(os.getenv("ADMIN_MAX_LOGIN_ATTEMPTS", "5"))
    lockout_seconds = float(os.getenv("ADMIN_LOCKOUT_SECONDS", "300"))

    # Check credentials
    valid_usernames = {ADMIN_USERNAME.lower(), "admin@caissaminds.com", "admin"}
    if req.username.strip().lower() not in valid_usernames or req.password != ADMIN_PASSWORD:
        locked = record_failed_login(ip, max_attempts=max_attempts, lockout_seconds=lockout_seconds)
        _anomaly_logger.log_event(
            event_type="ADMIN_LOGIN_FAILED",
            source_ip=ip,
            severity="HIGH",
            details={"username": req.username, "reason": "bad_credentials", "locked_out": locked}
        )
        if locked:
            raise HTTPException(status_code=429, detail="Account temporarily locked due to failed logins.")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # Optional TOTP 2FA verification (enforced when ADMIN_TOTP_ENABLED=true)
    if _totp_enabled():
        secret = os.getenv("ADMIN_TOTP_SECRET", "").strip()
        if not secret:
            raise HTTPException(status_code=503, detail="Admin TOTP is enabled but ADMIN_TOTP_SECRET is unset.")
        totp_ok = verify_totp(secret, req.totp_code) if req.totp_code else False
        backup_ok = (
            verify_and_consume_backup_code(req.backup_code, _get_backup_hashes())
            if (not totp_ok and req.backup_code)
            else False
        )
        if not (totp_ok or backup_ok):
            locked = record_failed_login(ip, max_attempts=max_attempts, lockout_seconds=lockout_seconds)
            _anomaly_logger.log_event(
                event_type="ADMIN_TOTP_FAILED",
                source_ip=ip,
                severity="HIGH",
                details={"username": req.username, "reason": "invalid_or_replayed_2fa", "locked_out": locked}
            )
            if locked:
                raise HTTPException(status_code=429, detail="Account temporarily locked due to failed 2FA attempts.")
            raise HTTPException(status_code=401, detail="Invalid or replayed 2FA code")

    clear_failed_logins(ip)
    # Success — create JWT
    token = create_admin_token(req.username)
    _anomaly_logger.log_event(
        event_type="ADMIN_LOGIN_SUCCESS",
        source_ip=ip,
        severity="LOW",
        details={"username": req.username}
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": req.username
    }
@app.get("/admin/totp/setup")
async def totp_setup(
    ip: str = Depends(require_ip_whitelist),
    payload: dict = Depends(require_admin_auth),
):
    """Returns Google Authenticator otpauth:// URI when ADMIN_TOTP_ENABLED=true."""
    if not _totp_enabled():
        raise HTTPException(status_code=404, detail="Admin TOTP 2FA is not enabled.")
    secret = os.getenv("ADMIN_TOTP_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="ADMIN_TOTP_SECRET is not configured.")
    account = str(payload.get("sub") or ADMIN_USERNAME)
    return {
        "issuer": "CaissaMinds-Admin",
        "account": account,
        "otpauth_uri": build_otpauth_uri(secret, account),
        "algorithm": "SHA1",
        "digits": 6,
        "period": 30,
    }


@app.get("/admin/whoami")
async def whoami(
    payload: dict = Depends(require_admin_auth)
):
    """
    TECHNICAL: Returns current admin session info from JWT.
    PLAIN ENGLISH: Shows who is currently logged in.
    Phase: 9 | Sprint: 9-1
    """
    return {
        "username": payload.get("sub"),
        "issued_at": payload.get("iat"),
        "expires": payload.get("exp")
    }


@app.get("/admin/traffic")
async def get_traffic_telemetry(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Returns live network socket metrics and connection breakdown using psutil.
    PLAIN ENGLISH: Live counter of real network sessions and socket traffic.
    """
    import psutil

    try:
        connections = psutil.Process().net_connections(kind="inet")
    except (psutil.AccessDenied, psutil.NoSuchProcess, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Live socket metrics are unavailable.") from exc

    established = sum(connection.status == psutil.CONN_ESTABLISHED for connection in connections)
    listening = sum(connection.status == psutil.CONN_LISTEN for connection in connections)

    return {
        "established_connections": established,
        "listening_sockets": listening,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
