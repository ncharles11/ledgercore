"""Redis-backed sliding-window rate limiter.

Limits:
  - Auth routes  (/api/v1/auth/*)  : 5 requests / minute
  - All other routes               : 100 requests / minute

Fail-open: if Redis is unavailable (``app.state.redis`` is ``None`` or the
INCR command raises), the request is allowed through.  This avoids a Redis
outage taking down the whole API.

Recovery: after a Redis error, Redis is skipped for ``_RETRY_AFTER_SECONDS``
(so an outage does not add a connect timeout to every request), then tried
again; redis-py reconnects by itself, so rate limiting resumes without a
restart of the API.
"""
from __future__ import annotations

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

_AUTH_PREFIX = "/api/v1/auth"
# Kubernetes probes are never rate-limited: kubelet calls them every few seconds.
_EXEMPT_PATHS = frozenset({"/healthz", "/readyz"})
_WINDOW_SECONDS = 60
_STANDARD_LIMIT = 100
_AUTH_LIMIT = 5
_RETRY_AFTER_SECONDS = 5.0

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: object) -> Response:  # type: ignore[override]
        state = request.app.state
        redis = getattr(state, "redis", None)
        if (
            redis is None
            or request.url.path in _EXEMPT_PATHS
            or time.monotonic() < getattr(state, "redis_retry_at", 0.0)
        ):
            return await call_next(request)  # type: ignore[operator]

        is_auth = request.url.path.startswith(_AUTH_PREFIX)
        limit = _AUTH_LIMIT if is_auth else _STANDARD_LIMIT
        ip = (request.client.host if request.client else None) or "unknown"
        bucket = int(time.time() // _WINDOW_SECONDS)
        key = f"rl:{ip}:{bucket}"

        try:
            count: int = await redis.incr(key)
            if count == 1:
                await redis.expire(key, _WINDOW_SECONDS)
        except Exception:
            state.redis_retry_at = time.monotonic() + _RETRY_AFTER_SECONDS
            logger.warning("Redis unavailable, rate limiting skipped for %ss", _RETRY_AFTER_SECONDS)
            return await call_next(request)  # type: ignore[operator]

        if count > limit:
            return Response(
                content='{"detail":"Rate limit exceeded"}',
                status_code=429,
                media_type="application/json",
                headers={
                    "Retry-After": str(_WINDOW_SECONDS),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        response: Response = await call_next(request)  # type: ignore[operator]
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, limit - count))
        return response
