"""Shared fixtures for integration tests.

The async SQLite in-memory engine lets us exercise the ORM mapping and
repository logic without requiring a live PostgreSQL instance.

Tables excluded from the SQLite fixture (PostgreSQL-only features):
  - ``webhook_subscriptions`` — JSONB column
  - ``credit_notes`` / ``credit_note_lines`` — not yet exercised
  - ``document_counters`` — uses INSERT … ON CONFLICT (PostgreSQL dialect)

Tests that need those tables are marked ``@pytest.mark.postgres`` and
skipped unless the ``INTEGRATION_DB_URL`` env-var points at a real Postgres.
"""
from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ledgercore.infrastructure.db.models import Base

# Tables whose DDL uses PostgreSQL-specific features (JSONB, ON CONFLICT …)
_POSTGRES_ONLY_TABLES = {"webhook_subscriptions", "credit_notes", "credit_note_lines"}


@pytest.fixture
async def async_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a fresh SQLite in-memory async session with all SQLite-compatible tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)

    sqlite_tables = [
        t
        for name, t in Base.metadata.tables.items()
        if name not in _POSTGRES_ONLY_TABLES
    ]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=sqlite_tables)

    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session

    await engine.dispose()


# ---------------------------------------------------------------------------
# Optional PostgreSQL fixture (skipped unless INTEGRATION_DB_URL is set)
# ---------------------------------------------------------------------------

_PG_URL = os.getenv("INTEGRATION_DB_URL", "")


@pytest.fixture
async def pg_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a PostgreSQL async session.  Skip if INTEGRATION_DB_URL is not set."""
    if not _PG_URL:
        pytest.skip("INTEGRATION_DB_URL not set — skipping PostgreSQL integration test")
    engine = create_async_engine(_PG_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session
    await engine.dispose()
