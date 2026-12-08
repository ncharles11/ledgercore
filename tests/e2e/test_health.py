"""Kubernetes probe endpoints (drydock platform)."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from httpx import AsyncClient


async def test_healthz_does_not_need_the_database(client: AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readyz_ok_when_the_database_answers(client: AsyncClient) -> None:
    response = await client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


async def test_readyz_503_when_the_database_fails(client: AsyncClient) -> None:
    from ledgercore.api.deps import get_session
    from ledgercore.api.main import app

    class _BrokenSession:
        async def execute(self, *_: object) -> None:
            raise ConnectionError("database unreachable")

    async def _broken() -> AsyncGenerator[_BrokenSession, None]:
        yield _BrokenSession()

    app.dependency_overrides[get_session] = _broken
    response = await client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"


async def test_probes_bypass_the_rate_limiter(client: AsyncClient) -> None:
    from ledgercore.api.main import app

    class _RedisMustNotBeCalled:
        async def incr(self, *_: object) -> int:
            raise AssertionError("probes must not be rate-limited")

    previous = getattr(app.state, "redis", None)
    app.state.redis = _RedisMustNotBeCalled()
    try:
        assert (await client.get("/healthz")).status_code == 200
    finally:
        app.state.redis = previous
