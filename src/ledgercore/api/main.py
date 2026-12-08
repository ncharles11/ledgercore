"""FastAPI application factory and entry point.

Usage (development):
    uvicorn ledgercore.api.main:app --reload

Usage (production via docker-compose):
    uvicorn ledgercore.api.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ledgercore.api.middleware.error_handler import register_error_handlers
from ledgercore.api.middleware.rate_limit import RateLimitMiddleware
from ledgercore.api.routers import health
from ledgercore.api.routers.v1 import auth, invoices, quotes, webhooks


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: open Redis on startup, close on shutdown."""
    try:
        import redis.asyncio as aioredis

        from ledgercore.config import get_settings

        r = aioredis.from_url(
            get_settings().redis_url,
            socket_connect_timeout=1,
            decode_responses=True,
        )
        await r.ping()
        app.state.redis = r
    except Exception:
        # Fail open — rate limiting is disabled when Redis is unavailable.
        app.state.redis = None

    yield

    if getattr(app.state, "redis", None) is not None:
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
