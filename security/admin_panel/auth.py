"""Password, IP whitelist, and JWT authentication for the admin panel."""
import os
import logging
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from jose import jwt, JWTError
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

load_dotenv()

logger = logging.getLogger("caissaminds.security.admin_auth")

def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: set {name} "
            "before starting the CaissaMinds Admin Panel."
        )
    return value


# Configuration from environment
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = _require_env("ADMIN_PASSWORD")
ADMIN_JWT_SECRET = _require_env("ADMIN_JWT_SECRET")

IP_WHITELIST = os.getenv(
    "ADMIN_IP_WHITELIST",
    "127.0.0.1,::1,localhost"
).split(",")
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = int(os.getenv("ADMIN_JWT_EXPIRY_HOURS", "8"))

security_scheme = HTTPBearer(auto_error=False)


def _trusted_proxies() -> set[str]:
    raw = os.getenv("TRUSTED_PROXIES", "")
    return {item.strip() for item in raw.split(",") if item.strip()}


def get_client_ip(request: Request) -> str:
    """
    TECHNICAL: Uses socket peer IP directly unless the peer is explicitly listed
               in TRUSTED_PROXIES, in which case X-Forwarded-For is honoured.
    PLAIN ENGLISH: Figures out the real visitor IP without letting attackers
                   spoof X-Forwarded-For to bypass IP whitelisting.
    """
    peer_ip = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded and peer_ip in _trusted_proxies():
        return forwarded.split(",")[0].strip()
    return peer_ip


async def require_ip_whitelist(request: Request) -> str:
    """
    TECHNICAL: FastAPI dependency that checks incoming IP against
               IP_WHITELIST. Raises 403 if not whitelisted.
               Called BEFORE any auth check. Logs unauthorized attempts.
    PLAIN ENGLISH: Blocks anyone whose IP is not on the approved list.
    Phase: 9 | Sprint: 9-1
    """
    client_ip = get_client_ip(request)
    if client_ip not in IP_WHITELIST:
        logger.warning(f"IP_BLOCKED ip={client_ip} whitelist={IP_WHITELIST}")
        try:
            from security.anomaly.anomaly_logger import AnomalyLogger
            AnomalyLogger().log_event(
                event_type="UNAUTHORIZED_IP_ADMIN_ACCESS",
                source_ip=client_ip,
                severity="CRITICAL",
                details={
                    "path": request.url.path,
                    "reason": "ip_not_whitelisted",
                    "action": "403_FORBIDDEN_BLOCKED"
                }
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=403,
            detail=f"IP {client_ip} not whitelisted for admin access"
        )
    return client_ip


def create_admin_token(username: str) -> str:
    """
    TECHNICAL: Creates a JWT token with username and expiry claims.
    PLAIN ENGLISH: Creates a login session token for the admin.
    Phase: 9 | Sprint: 9-1
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "exp": now + timedelta(hours=JWT_EXPIRY_HOURS),
        "iat": now,
        "iss": "caissaminds-admin"
    }
    return jwt.encode(payload, ADMIN_JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_admin_token(token: str) -> dict:
    """
    TECHNICAL: Decodes and validates JWT token.
               Raises JWTError on invalid/expired token.
    PLAIN ENGLISH: Checks if the admin's session token is still valid.
    Phase: 9 | Sprint: 9-1
    """
    return jwt.decode(
        token, ADMIN_JWT_SECRET,
        algorithms=[JWT_ALGORITHM]
    )


async def require_admin_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme)
) -> dict:
    """
    TECHNICAL: Combined auth dependency: IP whitelist + JWT verification.
               Requires valid Bearer token in Authorization header.
    PLAIN ENGLISH: Checks both IP whitelist and login token before
                   allowing access to admin endpoints.
    Phase: 9 | Sprint: 9-1
    """
    # IP whitelist check
    await require_ip_whitelist(request)

    if not credentials:
        try:
            from security.anomaly.anomaly_logger import AnomalyLogger
            AnomalyLogger().log_event(
                event_type="UNAUTHORIZED_ADMIN_ENTRY_ATTEMPT",
                source_ip=get_client_ip(request),
                severity="HIGH",
                details={"path": request.url.path, "reason": "missing_bearer_token", "action": "401_UNAUTHORIZED"}
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=401,
            detail="Authorization required"
        )

    try:
        payload = verify_admin_token(credentials.credentials)
        return payload
    except JWTError:
        try:
            from security.anomaly.anomaly_logger import AnomalyLogger
            AnomalyLogger().log_event(
                event_type="UNAUTHORIZED_ADMIN_ENTRY_ATTEMPT",
                source_ip=get_client_ip(request),
                severity="HIGH",
                details={"path": request.url.path, "reason": "invalid_or_expired_token", "action": "401_UNAUTHORIZED"}
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )
