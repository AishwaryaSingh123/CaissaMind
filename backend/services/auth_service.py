"""
Authentication service — password hashing and JWT lifecycle.

TECHNICAL: Uses pbkdf2_sha256 via passlib for password hashing and HS256 JWTs
           via python-jose. Access tokens expire in 30 min; refresh tokens carry
           type=refresh and are validated before re-issuing access tokens.
           JTI revocation store (in-memory) enables token invalidation on logout.

PLAIN ENGLISH: Handles secure login by scrambling passwords and issuing
time-limited login tokens the frontend can send with each request.
Tokens can be revoked on logout so stolen tokens cannot be reused.

Phase: 3 | Sprint: 9-security | Author: Antigravity
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.user import TokenPayload, TokenResponse, User, UserResponse

logger = logging.getLogger("caissaminds.auth")

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)

def _load_jwt_secret() -> str:
    secret = (os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY") or "").strip()
    if not secret:
        raise RuntimeError(
            "Missing required environment variable: set JWT_SECRET or SECRET_KEY "
            "before starting the CaissaMinds backend."
        )
    return secret


JWT_SECRET = _load_jwt_secret()
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

# ---------------------------------------------------------------------------
# JTI Revocation Store (Redis with TTL when REDIS_URL is set; TTL in-mem fallback)
# ---------------------------------------------------------------------------
from backend.database.redis_client import is_key_revoked, revoke_key_with_ttl

_REVOKED_JTI_PREFIX = "jwt:revoked:"
_DEFAULT_JTI_TTL_SECONDS = max(60, ACCESS_TOKEN_MINUTES * 60)


def revoke_jti(jti: str, ttl_seconds: int | None = None) -> None:
    """
    TECHNICAL: Stores a revoked JTI key with bounded TTL in Redis (or TTL-pruned
               in-memory fallback when Redis is unset/offline).
    PLAIN ENGLISH: Marks a token as logged out without leaking memory forever.
    """
    ttl = max(1, int(ttl_seconds if ttl_seconds is not None else _DEFAULT_JTI_TTL_SECONDS))
    revoke_key_with_ttl(f"{_REVOKED_JTI_PREFIX}{jti}", ttl)
    logger.info("TOKEN_REVOKED jti=%s ttl=%ss", jti, ttl)


def is_jti_revoked(jti: str) -> bool:
    """
    TECHNICAL: Returns True if the JTI revocation key is still active (unexpired).
    PLAIN ENGLISH: Checks if a token has been invalidated.
    """
    return is_key_revoked(f"{_REVOKED_JTI_PREFIX}{jti}")


# ---------------------------------------------------------------------------
# Startup security assertion
# ---------------------------------------------------------------------------

def assert_production_secrets() -> None:
    """
    TECHNICAL: Raises RuntimeError if JWT_SECRET / SECRET_KEY is missing or blank.
               Call from app startup.
    PLAIN ENGLISH: Crashes the server at boot if the secret signing key is not configured.
    Phase: 9-security
    """
    if not (JWT_SECRET or "").strip():
        raise RuntimeError(
            "SECURITY: Missing required environment variable JWT_SECRET (or SECRET_KEY). "
            "Set a strong random secret in your environment before starting the server."
        )


def _require_jwt_secret() -> str:
    """
    TECHNICAL: Returns JWT signing secret.
    PLAIN ENGLISH: Gets the secret key for token signing.
    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return JWT_SECRET


def hash_password(plain_password: str) -> str:
    """
    TECHNICAL: Hashes a plaintext password with pbkdf2_sha256 and random salt.

    PLAIN ENGLISH: Converts a password into scrambled text that can be stored
    safely in the database.

    Args:
        plain_password: Raw password from registration form.

    Returns:
        pbkdf2_sha256 password hash.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    TECHNICAL: Compares plaintext password against stored hash.

    PLAIN ENGLISH: Checks whether the password someone typed matches the one
    on file without storing the raw password.

    Args:
        plain_password: Password supplied at login.
        hashed_password: Stored hash.

    Returns:
        True when passwords match.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return pwd_context.verify(plain_password, hashed_password)


async def async_hash_password(plain_password: str) -> str:
    """Runs password hashing off the asyncio event loop."""
    return await asyncio.to_thread(hash_password, plain_password)


async def async_verify_password(plain_password: str, hashed_password: str) -> bool:
    """Runs password verification off the asyncio event loop."""
    return await asyncio.to_thread(verify_password, plain_password, hashed_password)


def create_access_token(user_id: int) -> str:
    """
    TECHNICAL: Builds a short-lived JWT with sub=user_id, type=access, jti=uuid4.

    PLAIN ENGLISH: Creates a temporary login pass the app accepts for API calls.

    Args:
        user_id: Primary key of authenticated user.

    Returns:
        Signed JWT access token.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": expire,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, _require_jwt_secret(), algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: int) -> str:
    """
    TECHNICAL: Builds a longer-lived JWT with sub=user_id, type=refresh, jti=uuid4.

    PLAIN ENGLISH: Creates a renewal token used to get a fresh access token
    without typing the password again.

    Args:
        user_id: Primary key of authenticated user.

    Returns:
        Signed JWT refresh token.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=REFRESH_TOKEN_DAYS)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "iat": now,
        "exp": expire,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, _require_jwt_secret(), algorithm=JWT_ALGORITHM)


def create_token_pair(user_id: int) -> TokenResponse:
    """
    TECHNICAL: Returns access and refresh tokens as a TokenResponse model.

    PLAIN ENGLISH: Hands back both tokens the frontend needs after login.

    Args:
        user_id: Primary key of authenticated user.

    Returns:
        Access and refresh token pair.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return TokenResponse(
        access_token=create_access_token(user_id),
        refresh_token=create_refresh_token(user_id),
    )


def decode_token(token: str) -> TokenPayload:
    """
    TECHNICAL: Validates JWT signature, expiry, and JTI revocation status.
               Raises HTTPException on any failure.

    PLAIN ENGLISH: Checks whether a token is real, unexpired, and not revoked.

    Args:
        token: Encoded JWT string.

    Returns:
        Parsed token payload.

    Raises:
        HTTPException: When token is invalid, expired, or revoked.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    try:
        payload = jwt.decode(token, _require_jwt_secret(), algorithms=[JWT_ALGORITHM])
        token_data = TokenPayload.model_validate(payload)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    # JTI revocation check
    if token_data.jti and is_jti_revoked(token_data.jti):
        logger.warning("REVOKED_TOKEN_USED jti=%s", token_data.jti)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked — please log in again",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token_data


def get_user_by_email(db: Session, email: str) -> User | None:
    """
    TECHNICAL: Queries users table by indexed email column.

    PLAIN ENGLISH: Looks up an account using the email address.

    Args:
        db: SQLAlchemy session.
        email: Email address to search.

    Returns:
        User row if found, otherwise None.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return db.query(User).filter(User.email == email).first()


def get_user_by_id(db: Session, user_id: int) -> User | None:
    """
    TECHNICAL: Queries users table by primary key.

    PLAIN ENGLISH: Loads a user account from its numeric ID.

    Args:
        db: SQLAlchemy session.
        user_id: User primary key.

    Returns:
        User row if found, otherwise None.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return db.query(User).filter(User.id == user_id).first()


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """
    TECHNICAL: Loads user by email and verifies password hash.

    PLAIN ENGLISH: Confirms email and password belong to a valid account.

    Args:
        db: SQLAlchemy session.
        email: Login email.
        password: Login password.

    Returns:
        Authenticated user or None when credentials fail.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.hashed_password):
        return None
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    TECHNICAL: FastAPI dependency that validates Bearer access token and loads user.
               Also checks JTI revocation (supports logout).

    PLAIN ENGLISH: Figures out who is logged in from the Authorization header.

    Args:
        credentials: Parsed Authorization header.
        db: SQLAlchemy session.

    Returns:
        Authenticated active user.

    Raises:
        HTTPException: When token missing, invalid, revoked, or user inactive.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_token(credentials.credentials)
    if payload.type != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = get_user_by_id(db, int(payload.sub))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user_response(current_user: User = Depends(get_current_user)) -> UserResponse:
    """
    TECHNICAL: Converts authenticated SQLAlchemy user to Pydantic response model.

    PLAIN ENGLISH: Returns the logged-in user's public profile fields.

    Args:
        current_user: Authenticated user from dependency chain.

    Returns:
        Public user profile.

    Phase: 3 | Sprint: 9 | Author: Cursor
    """
    return UserResponse.model_validate(current_user)
