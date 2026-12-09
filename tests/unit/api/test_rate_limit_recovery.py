"""Rate limiting must survive a Redis outage and resume when Redis is back.

Before this fix the API checked Redis once at startup: if Redis was not ready,
``app.state.redis`` stayed ``None`` and rate limiting was off until a restart.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from ledgercore.api import main
from ledgercore.api.middleware import rate_limit
from ledgercore.api.middleware.rate_limit import RateLimitMiddleware


class FlakyRedis:
    """In-memory stand-in for redis.asyncio.Redis that can be switched off."""

    def __init__(self, up: bool = True) -> None:
        self.up = up
        self.calls = 0
        self.counts: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.calls += 1
        if not self.up:
            raise ConnectionError("redis down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, seconds: int) -> bool:
        return True


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    return now


def _app(redis: FlakyRedis) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.get("/ping")
    async def ping() -> dict[str, bool]:
        return {"ok": True}

    app.state.redis = redis
    app.state.redis_retry_at = 0.0
    return app


async def _get(app: FastAPI, path: str = "/ping"):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        return await c.get(path)


async def test_redis_down_fails_open_without_rate_limit_headers(clock: list[float]) -> None:
    app = _app(FlakyRedis(up=False))
    r = await _get(app)
    assert r.status_code == 200
    assert "X-RateLimit-Limit" not in r.headers


async def test_redis_is_not_retried_during_backoff(clock: list[float]) -> None:
    redis = FlakyRedis(up=False)
    app = _app(redis)
    await _get(app)
    assert redis.calls == 1
    clock[0] += rate_limit._RETRY_AFTER_SECONDS - 1
    await _get(app)
    assert redis.calls == 1  # skipped: no connect timeout added to every request


async def test_rate_limiting_resumes_after_redis_recovers(clock: list[float]) -> None:
    redis = FlakyRedis(up=False)
    app = _app(redis)
    await _get(app)
    redis.up = True
    clock[0] += rate_limit._RETRY_AFTER_SECONDS + 1
    r = await _get(app)
    assert r.status_code == 200
    assert r.headers["X-RateLimit-Limit"] == str(rate_limit._STANDARD_LIMIT)


async def test_limit_still_enforced_when_redis_is_up(clock: list[float]) -> None:
    app = _app(FlakyRedis(up=True))
    for _ in range(rate_limit._AUTH_LIMIT):
        assert (await _get(app, "/api/v1/auth/login")).status_code != 429
    assert (await _get(app, "/api/v1/auth/login")).status_code == 429


async def test_lifespan_keeps_a_client_when_redis_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Settings:
        redis_url = "redis://127.0.0.1:1/0"  # nothing listens on port 1

    monkeypatch.setattr(main, "get_settings", lambda: Settings())
    app = FastAPI()
    async with main.lifespan(app):
        assert app.state.redis is not None
        assert app.state.redis_retry_at == 0.0
