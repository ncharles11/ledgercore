"""Composition root — wires use cases with concrete infrastructure adapters.

Each function is a FastAPI dependency.  FastAPI's DI caches ``get_session``
within a single request, so ``SqlAlchemyUnitOfWork`` and
``SqlAlchemyNumberAllocator`` share exactly one ``AsyncSession`` (and therefore
one DB transaction), which is the invariant required for the
``SELECT … FOR UPDATE`` lock to work correctly (architecture §4.2).
"""
from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.api.deps import get_session
from ledgercore.application.invoices.create_invoice import CreateInvoice
from ledgercore.application.invoices.validate_invoice import ValidateInvoice
from ledgercore.application.quotes.convert_quote_to_invoice import ConvertQuoteToInvoice
from ledgercore.application.quotes.create_quote import CreateQuote
from ledgercore.infrastructure.clock import SystemClock
from ledgercore.infrastructure.db.numbering import SqlAlchemyNumberAllocator
from ledgercore.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from ledgercore.infrastructure.tasks.dispatcher import CeleryTaskDispatcher


def get_create_invoice_uc(
    session: AsyncSession = Depends(get_session),
) -> CreateInvoice:
    return CreateInvoice(uow=SqlAlchemyUnitOfWork(session))


def get_validate_invoice_uc(
    session: AsyncSession = Depends(get_session),
) -> ValidateInvoice:
    return ValidateInvoice(
        uow=SqlAlchemyUnitOfWork(session),
        number_allocator=SqlAlchemyNumberAllocator(session),
        task_dispatcher=CeleryTaskDispatcher(),
        clock=SystemClock(),
    )


def get_create_quote_uc(
    session: AsyncSession = Depends(get_session),
) -> CreateQuote:
    return CreateQuote(uow=SqlAlchemyUnitOfWork(session))


def get_convert_quote_uc(
    session: AsyncSession = Depends(get_session),
) -> ConvertQuoteToInvoice:
    return ConvertQuoteToInvoice(
        uow=SqlAlchemyUnitOfWork(session),
        clock=SystemClock(),
    )
