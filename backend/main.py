"""
CaissaMinds FastAPI application entry point.

TECHNICAL: Instantiates FastAPI, configures CORS from environment, mounts
SlowAPI rate-limiter, adds HTTP security headers middleware, asserts
production secrets on startup, and registers all routers.

PLAIN ENGLISH: Starts the backend server with rate limiting, security
headers, and all API routes wired up.

Phase: 3 | Sprint: 9-security | Author: Antigravity
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from backend.database import init_mongo_indexes, init_postgres
from backend.limiter import limiter
from backend.metrics import is_metrics_enabled, record_request, render_prometheus
from backend.middleware.llm_input_guard import LLMInputGuardMiddleware
from backend.routers import analysis, auth, coaching, comms, face_scores, games, puzzles, rooms, support_tickets

load_dotenv()

logger = logging.getLogger("caissaminds.main")

PREMIUM_MODE = os.getenv("PREMIUM_MODE", "false").lower() == "true"
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")


def create_app() -> FastAPI:
    """
    TECHNICAL: Builds FastAPI instance with:
               - SlowAPI rate-limiter (global + per-route)
               - HTTP security headers middleware (CSP, HSTS, X-Frame-Options, etc.)
               - CORS from environment (no wildcard allowed)
               - All API routers
               - Startup secret assertion

    PLAIN ENGLISH: Creates the backend app with rate limiting and security
                   headers applied to every response.

    Returns:
        Configured FastAPI application.

    Phase: 3 | Sprint: 9-security | Author: Antigravity
    """
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """
        TECHNICAL: Asserts production secrets, creates PostgreSQL tables
                   and MongoDB indexes at boot.
        PLAIN ENGLISH: Validates configuration and prepares databases
                       before serving requests.
        Phase: 9-security | Author: Antigravity
        """
        from backend.services.auth_service import assert_production_secrets
        try:
            assert_production_secrets()
        except RuntimeError as exc:
            logger.critical("SECURITY STARTUP FAILURE: %s", exc)
            raise

        init_postgres()
        logger.info("DATABASE_CONNECTED: Relational storage tables initialized successfully.")
        from backend.database import SessionLocal
        from backend.services.sample_game_history import ensure_sample_games_for_all_users

        sample_db = SessionLocal()
        try:
            seeded = ensure_sample_games_for_all_users(sample_db)
            if seeded:
                logger.info("SAMPLE_GAME_HISTORY_READY: added %d records across existing profiles.", seeded)
        finally:
            sample_db.close()

        if os.getenv("SKIP_MONGO_STARTUP", "false").lower() != "true":
            try:
                init_mongo_indexes()
            except Exception as exc:
                logger.info("MongoDB offline — running in standalone local mode (%s)", exc)

        import asyncio

        pubsub_stop = asyncio.Event()
        pubsub_task = None
        if (os.getenv("REDIS_URL") or "").strip():
            pubsub_task = asyncio.create_task(rooms.run_room_pubsub_listener(pubsub_stop))

        try:
            yield
        finally:
            pubsub_stop.set()
            if pubsub_task is not None:
                pubsub_task.cancel()
                try:
                    await pubsub_task
                except (asyncio.CancelledError, Exception):
                    pass

    application = FastAPI(
        title="CaissaMinds API",
        version="0.1.0",
        description="Personalised AI chess coaching backend",
        lifespan=lifespan,
    )

    # â”€â”€ Rate Limiter â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    application.add_middleware(SlowAPIMiddleware)
    application.add_middleware(LLMInputGuardMiddleware)

    # â”€â”€ CORS â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in CORS_ORIGINS if origin.strip()],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    # â”€â”€ HTTP Security Headers Middleware â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    @application.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        """
        TECHNICAL: Injects HTTP security headers on every response.
                   Headers applied:
                   - Content-Security-Policy  (XSS mitigation)
                   - X-Content-Type-Options   (MIME sniffing prevention)
                   - X-Frame-Options          (clickjacking prevention)
                   - Referrer-Policy          (referrer leakage control)
                   - Permissions-Policy       (browser feature restriction)
                   - Strict-Transport-Security (HTTPS enforcement â€” enable in prod)
        PLAIN ENGLISH: Adds browser security protections to every page response.
        Phase: 9-security
        """
        started = time.perf_counter()
        response = await call_next(request)
        if is_metrics_enabled() and request.url.path != "/metrics":
            record_request(request.method, request.url.path, response.status_code, time.perf_counter() - started)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "connect-src 'self' ws: wss: http://localhost:* ws://localhost:*; "
            "frame-ancestors 'none';"
        )
        # Enable HSTS only in production (HTTP in local dev)
        if os.getenv("APP_ENV", "development").lower() == "production":
            response.headers["Strict-Transport-Security"] = (
                "max-age=63072000; includeSubDomains; preload"
            )
        return response

    # â”€â”€ Banned IP Firewall Middleware â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    @application.middleware("http")
    async def banned_ip_firewall_middleware(request: Request, call_next):
        """
        TECHNICAL: Enforces real-time IP ban blocking against BannedIPStore.
                   Blocks banned clients with HTTP 403 Forbidden.
        PLAIN ENGLISH: Firewall check that immediately stops banned attackers from accessing the app.
        Phase: 9-security
        """
        request_started = time.perf_counter()
        peer_ip = request.client.host if request.client else "unknown"
        trusted_proxies = {
            p.strip() for p in os.getenv("TRUSTED_PROXIES", "").split(",") if p.strip()
        }
        forwarded = request.headers.get("X-Forwarded-For")
        client_ip = (
            forwarded.split(",")[0].strip()
            if (forwarded and peer_ip in trusted_proxies)
            else peer_ip
        )

        try:
            from backend.database.redis_client import ip_ban_cache_add, ip_ban_cache_contains

            cached_ban = ip_ban_cache_contains(client_ip)
            is_banned = cached_ban
            if is_banned is None:
                from security.database.banned_ips import BannedIPStore
                is_banned = BannedIPStore().is_banned(client_ip)
                if is_banned:
                    ip_ban_cache_add(client_ip)

            if is_banned:
                from security.anomaly.anomaly_logger import AnomalyLogger
                attack_time = datetime.now(timezone.utc).isoformat()
                defense_time = datetime.now(timezone.utc).isoformat()
                elapsed_ms = (time.perf_counter() - request_started) * 1000
                AnomalyLogger().log_event(
                    event_type="BANNED_IP_ACCESS_BLOCKED",
                    source_ip=client_ip,
                    destination=request.url.path,
                    severity="HIGH",
                    details={
                        "method": request.method,
                        "attack_time": attack_time,
                        "defense_time": defense_time,
                        "time_difference": f"{elapsed_ms:.2f}ms",
                        "defense_action": "HTTP_403_BLOCKED",
                    },
                )
                return JSONResponse(
                    status_code=403,
                    content={"detail": f"Access denied: IP {client_ip} has been blocked by CaissaMinds security firewall."}
                )
        except Exception as exc:
            logger.error("FIREWALL_CHECK_ERROR ip=%s path=%s err=%s", client_ip, request.url.path, exc)
            if os.getenv("FIREWALL_FAIL_CLOSED", "false").strip().lower() == "true":
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Security firewall temporarily unavailable."},
                )

        return await call_next(request)

    # â”€â”€ Routers (mounted both directly and with /api prefix for frontend compatibility) â”€â”€
    for prefix in ["", "/api"]:
        application.include_router(auth.router, prefix=prefix)
        application.include_router(games.router, prefix=prefix)
        application.include_router(analysis.router, prefix=prefix)
        application.include_router(puzzles.router, prefix=prefix)
        application.include_router(rooms.router, prefix=prefix)
        application.include_router(face_scores.router, prefix=prefix)
        application.include_router(coaching.router, prefix=prefix)
        application.include_router(support_tickets.router, prefix=prefix)
        application.include_router(comms.router, prefix=prefix)

    # â”€â”€ Startup â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    @application.get("/health")
    def health_check() -> dict[str, str | bool]:
        """
        TECHNICAL: Lightweight liveness endpoint for container health checks.
        PLAIN ENGLISH: Tells monitoring tools that the API is running.
        Returns:
            Service status payload.
        Phase: 3 | Sprint: 9 | Author: Cursor
        """
        return {"status": "ok", "premium_mode": PREMIUM_MODE}

    @application.get("/metrics", include_in_schema=False)
    def prometheus_metrics():
        if not is_metrics_enabled():
            return JSONResponse(status_code=404, content={"detail": "Metrics disabled."})
        return PlainTextResponse(
            render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    return application


app = create_app()
