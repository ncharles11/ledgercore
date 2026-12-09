"""E2E test fixtures.

Uses an in-memory SQLite database (no Postgres required) and overrides:
  - ``get_session``        → the test SQLite session
  - ``get_validate_invoice_uc`` → wired with FakeNumberAllocator + FakeTaskDispatcher
    so that the PostgreSQL-specific ON CONFLICT numbering and Redis/Celery
    task dispatch are not triggered.

Redis is not running in tests: the rate limiter fails open (requests pass,
no rate-limit headers) whether ``app.state.redis`` is unset or unreachable.
"""
from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ledgercore.infrastructure.db.models import Base

_POSTGRES_ONLY = {"webhook_subscriptions", "credit_notes", "credit_note_lines"}


@pytest.fixture
async def async_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    tables = [t for name, t in Base.metadata.tables.items() if name not in _POSTGRES_ONLY]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=tables)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(async_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    from ledgercore.api.composition import get_validate_invoice_uc
    from ledgercore.api.deps import get_session
    from ledgercore.api.main import app
    from ledgercore.application.invoices.validate_invoice import ValidateInvoice
    from ledgercore.infrastructure.clock import SystemClock
    from ledgercore.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
    from tests.unit.application.fakes import FakeNumberAllocator, FakeTaskDispatcher

    # Shared fakes — created once per test so state (seq counters) is isolated.
    _allocator = FakeNumberAllocator()
    _dispatcher = FakeTaskDispatcher()
    _clock = SystemClock()

    async def _override_session() -> AsyncGenerator[AsyncSession, None]:
        yield async_session

    def _override_validate_uc() -> ValidateInvoice:
        return ValidateInvoice(
            uow=SqlAlchemyUnitOfWork(async_session),
            number_allocator=_allocator,
            task_dispatcher=_dispatcher,
            clock=_clock,
        )

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_validate_invoice_uc] = _override_validate_uc

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as c:
        yield c

    app.dependency_overrides.clear()
