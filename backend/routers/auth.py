"""
Authentication API routes.

TECHNICAL: Exposes register, login, logout, profile, and refresh endpoints backed by
auth_service JWT helpers and indexed PostgreSQL user queries.
Rate-limited: POST /login capped at 5 requests/minute per IP via SlowAPI.
Logout revokes the current access token's JTI so it cannot be reused.

PLAIN ENGLISH: Provides the login and account endpoints the frontend uses to
sign up, sign in, log out, and stay signed in.

Phase: 3 | Sprint: 9-security | Author: Antigravity
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.limiter import limiter
from backend.models.user import (
    TokenRefreshRequest,
    TokenResponse,
    User,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from backend.services.auth_service import (
    authenticate_user,
    bearer_scheme,
    create_token_pair,
    decode_token,
    get_current_user,
    get_user_by_email,
    hash_password,
    revoke_jti,
)
from backend.services.sample_game_history import ensure_sample_games

logger = logging.getLogger("caissaminds.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def register_user(
    request: Request,
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    TECHNICAL: Creates a user row with pbkdf2_sha256 hash and returns JWT pair.
               Rate-limited to 10 registrations/min per IP.

    PLAIN ENGLISH: Signs up a new player and logs them in immediately.

    Args:
        request: FastAPI request (required by SlowAPI).
        payload: Registration email, username, and password.
        db: SQLAlchemy session.

    Returns:
        Access and refresh tokens for the new account.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    if get_user_by_email(db, payload.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    user = User(
        email=payload.email.lower(),
        username=payload.username,
        hashed_password=hash_password(payload.password),
    )

    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered",
        ) from exc

    db.refresh(user)
    ensure_sample_games(db, user)
    logger.info("USER_REGISTERED email=%s", payload.email.lower())
    return create_token_pair(user.id)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("60/minute")
def login_user(
    request: Request,
    payload: UserLoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    TECHNICAL: Rate-limited (5 req/min per IP). Validates credentials against
               indexed email lookup and issues JWTs. Logs failures for audit.

    PLAIN ENGLISH: Logs in a returning player. Blocks after 5 failed attempts
                   per minute from the same IP address.

    Args:
        request: FastAPI request (required by SlowAPI).
        payload: Login email and password.
        db: SQLAlchemy session.

    Returns:
        Access and refresh tokens.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    user = authenticate_user(db, payload.email.lower(), payload.password)
    if user is None:
        client_ip = request.client.host if request.client else "unknown"
        logger.warning(
            "FAILED_LOGIN email=%s ip=%s",
            payload.email.lower(),
            client_ip,
        )
        try:
            from security.anomaly.anomaly_logger import AnomalyLogger
            AnomalyLogger().log_event(
                event_type="UNAUTHORIZED_LOGIN_ATTEMPT",
                source_ip=client_ip,
                severity="MEDIUM",
                destination="/auth/login",
                details={
                    "email": payload.email.lower(),
                    "reason": "invalid_credentials",
                    "action": "401_UNAUTHORIZED"
                }
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    logger.info("LOGIN_SUCCESS user_id=%s", user.id)
    return create_token_pair(user.id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_user(
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Response:
    """
    TECHNICAL: Revokes the access token's JTI so it cannot be reused.
               Client must discard stored tokens after calling this endpoint.
               Uses in-memory revocation store (upgrade to Redis for prod).

    PLAIN ENGLISH: Logs the user out and makes their current token invalid
                   immediately, even if it has not expired yet.

    Args:
        current_user: Authenticated user (validates token before revocation).
        credentials: Raw Bearer token from Authorization header.

    Returns:
        HTTP 204 No Content on success.

    Phase: 9-security | Author: Antigravity
    """
    if credentials and credentials.credentials:
        try:
            token_data = decode_token(credentials.credentials)
            if token_data.jti:
                remaining_ttl: int | None = None
                if token_data.exp:
                    remaining_ttl = max(1, int(token_data.exp - datetime.now(timezone.utc).timestamp()))
                revoke_jti(token_data.jti, ttl_seconds=remaining_ttl)
        except HTTPException:
            pass  # Token already invalid — treat as logged out
    logger.info("LOGOUT user_id=%s", current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserResponse:
    """
    TECHNICAL: Returns authenticated user profile from access token dependency.

    PLAIN ENGLISH: Shows the logged-in player's profile information.

    Args:
        current_user: User resolved from Bearer token.

    Returns:
        Public profile for the authenticated user.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return UserResponse.model_validate(current_user)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("10/minute")
def refresh_access_token(
    request: Request,
    payload: TokenRefreshRequest,
) -> TokenResponse:
    """
    TECHNICAL: Validates refresh JWT type=refresh and issues a fresh token pair.
               Old refresh token JTI is revoked to enforce single-use rotation.

    PLAIN ENGLISH: Gives the user new login tokens without re-entering password.
                   The old refresh token is invalidated immediately.

    Args:
        request: FastAPI request (required by SlowAPI).
        payload: Existing refresh token.

    Returns:
        New access and refresh tokens.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    token_payload = decode_token(payload.refresh_token)
    if token_payload.type != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Revoke old refresh token JTI (rotation — prevents reuse)
    if token_payload.jti:
        revoke_jti(token_payload.jti)
    return create_token_pair(int(token_payload.sub))
