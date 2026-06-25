from __future__ import annotations

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.application.ports.repositories import (
    InvoiceRepo,
    QuoteRepo,
    UserRepo,
    WebhookRepo,
)
from ledgercore.application.ports.unit_of_work import UnitOfWork
from ledgercore.infrastructure.db.repositories import (
    SqlAlchemyInvoiceRepo,
    SqlAlchemyQuoteRepo,
    SqlAlchemyUserRepo,
    SqlAlchemyWebhookRepo,
)


class SqlAlchemyUnitOfWork(UnitOfWork):
    """SQLAlchemy-backed transactional boundary.

    The *session* is supplied by the caller (FastAPI dependency or Celery task)
    so that both this UoW **and** ``SqlAlchemyNumberAllocator`` can share the
    exact same database connection, keeping ``SELECT … FOR UPDATE`` locks valid
    until the commit (architecture §4.2).
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._invoices_repo = SqlAlchemyInvoiceRepo(session)
        self._quotes_repo = SqlAlchemyQuoteRepo(session)
        self._users_repo = SqlAlchemyUserRepo(session)
        self._webhooks_repo = SqlAlchemyWebhookRepo(session)

    # ------------------------------------------------------------------
    # Repository accessors
    # ------------------------------------------------------------------

    @property
    def invoices(self) -> InvoiceRepo:
        return self._invoices_repo

    @property
    def quotes(self) -> QuoteRepo:
        return self._quotes_repo

    @property
    def users(self) -> UserRepo:
        return self._users_repo

    @property
    def webhooks(self) -> WebhookRepo:
        return self._webhooks_repo

    # ------------------------------------------------------------------
    # Transaction control
    # ------------------------------------------------------------------

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()

    # ------------------------------------------------------------------
    # Async context manager — session lifecycle is managed by the caller
    # ------------------------------------------------------------------

    async def __aenter__(self) -> SqlAlchemyUnitOfWork:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if exc_type is not None:
            await self.rollback()
