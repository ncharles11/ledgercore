"""FastAPI application factory and entry point.

Usage (development):
    uvicorn ledgercore.api.main:app --reload

Usage (production via docker-compose):
    uvicorn ledgercore.api.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ledgercore.api.middleware.error_handler import register_error_handlers
from ledgercore.api.middleware.rate_limit import RateLimitMiddleware
from ledgercore.api.routers import health
from ledgercore.api.routers.v1 import auth, invoices, quotes, webhooks
from ledgercore.config import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: create the Redis client on startup, close it on shutdown.

    The client is always created, even if Redis is unreachable at startup:
    redis-py connects lazily and reconnects on later commands, so rate limiting
    resumes on its own once Redis is back (see RateLimitMiddleware).
    """
    app.state.redis = aioredis.from_url(
        get_settings().redis_url,
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=True,
    )
    app.state.redis_retry_at = 0.0
    try:
        await app.state.redis.ping()
    except Exception:
        logger.warning("Redis unreachable at startup; rate limiting fails open until it is back")

    yield

    await app.state.redis.aclose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="LedgerCore API",
        description="Invoice & quote management — Clean Architecture",
        version="1.0.0",
        lifespan=lifespan,
        redirect_slashes=False,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # ------------------------------------------------------------------
    # Exception handlers (domain → HTTP)
    # ------------------------------------------------------------------
    register_error_handlers(app)

    # ------------------------------------------------------------------
    # Middleware  (order: outermost first)
    # ------------------------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # tighten in production via env-var
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware)

    # ------------------------------------------------------------------
    # Routers
    # ------------------------------------------------------------------
    app.include_router(health.router)  # /healthz, /readyz (Kubernetes probes)
    _prefix = "/api/v1"
    app.include_router(auth.router, prefix=_prefix)
    app.include_router(invoices.router, prefix=_prefix)
    app.include_router(quotes.router, prefix=_prefix)
    app.include_router(webhooks.router, prefix=_prefix)

    # ------------------------------------------------------------------
    # Security response headers (added via a lightweight middleware)
    # ------------------------------------------------------------------
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import Response

    class SecurityHeadersMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: object) -> Response:  # type: ignore[override]
            response: Response = await call_next(request)  # type: ignore[operator]
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            return response

    app.add_middleware(SecurityHeadersMiddleware)

    return app


app = create_app()
