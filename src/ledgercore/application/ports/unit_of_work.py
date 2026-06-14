from __future__ import annotations

from abc import ABC, abstractmethod
from types import TracebackType

from ledgercore.application.ports.repositories import (
    InvoiceRepo,
    QuoteRepo,
    UserRepo,
    WebhookRepo,
)


class UnitOfWork(ABC):
    """Transactional boundary — one DB transaction per use-case execution.

    Usage::

        async with uow:
            invoice = await uow.invoices.get(invoice_id)
            updated  = transition_invoice(invoice, InvoiceStatus.SENT, number=num)
            await uow.invoices.save(updated)
            await uow.commit()

    ``__aexit__`` calls ``rollback()`` automatically on exception so callers
    never need an explicit rollback in the happy path.

    The concrete implementation (``infrastructure/db/unit_of_work.py``) binds
    all repo properties and the ``NumberAllocator`` to the same SQLAlchemy async
    session so that ``SELECT … FOR UPDATE`` locks are held within the transaction.
    """

    # ------------------------------------------------------------------
    # Repository accessors
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def invoices(self) -> InvoiceRepo: ...

    @property
    @abstractmethod
    def quotes(self) -> QuoteRepo: ...

    @property
    @abstractmethod
    def users(self) -> UserRepo: ...

    @property
    @abstractmethod
    def webhooks(self) -> WebhookRepo: ...

    # ------------------------------------------------------------------
    # Transaction control
    # ------------------------------------------------------------------

    @abstractmethod
    async def commit(self) -> None:
        """Flush and commit the current transaction."""

    @abstractmethod
    async def rollback(self) -> None:
        """Roll back the current transaction without raising."""

    # ------------------------------------------------------------------
    # Async context manager
    # ------------------------------------------------------------------

    @abstractmethod
    async def __aenter__(self) -> UnitOfWork: ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...
