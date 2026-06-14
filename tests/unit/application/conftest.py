"""Pytest fixtures wiring in-memory fakes to the four use cases under test.

Every fixture is function-scoped (the pytest default) so each test gets fresh,
isolated state — no in-memory store or recorded-call list leaks between tests.
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest

from ledgercore.application.invoices.create_invoice import (
    CreateInvoice,
    CreateInvoiceCommand,
    CreateInvoiceResult,
    LineItemInput,
)
from ledgercore.application.invoices.validate_invoice import ValidateInvoice
from ledgercore.application.quotes.convert_quote_to_invoice import (
    ConvertQuoteToInvoice,
)
from ledgercore.application.quotes.create_quote import (
    CreateQuote,
    CreateQuoteCommand,
    CreateQuoteResult,
)
from ledgercore.domain.shared.vat import VatRate

from tests.unit.application.fakes import (
    FakeClock,
    FakeNumberAllocator,
    FakeTaskDispatcher,
    FakeUoW,
)

# Deterministic identifiers so equality assertions never depend on randomness.
_COMPANY_ID = uuid.UUID("00000000-0000-0000-0000-0000000000d1")
_CLIENT_ID = uuid.UUID("00000000-0000-0000-0000-0000000000e1")

_ISSUE_DATE = datetime.date(2026, 6, 14)
_DUE_DATE = datetime.date(2026, 7, 14)
_VALID_UNTIL = datetime.date(2026, 7, 14)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def number_allocator() -> FakeNumberAllocator:
    return FakeNumberAllocator()


@pytest.fixture
def task_dispatcher() -> FakeTaskDispatcher:
    return FakeTaskDispatcher()


@pytest.fixture
def uow() -> FakeUoW:
    return FakeUoW()


@pytest.fixture
def create_invoice_uc(uow: FakeUoW) -> CreateInvoice:
    return CreateInvoice(uow)


@pytest.fixture
def validate_invoice_uc(
    uow: FakeUoW,
    number_allocator: FakeNumberAllocator,
    task_dispatcher: FakeTaskDispatcher,
    clock: FakeClock,
) -> ValidateInvoice:
    return ValidateInvoice(uow, number_allocator, task_dispatcher, clock)


@pytest.fixture
def create_quote_uc(uow: FakeUoW) -> CreateQuote:
    return CreateQuote(uow)


@pytest.fixture
def convert_quote_uc(uow: FakeUoW, clock: FakeClock) -> ConvertQuoteToInvoice:
    return ConvertQuoteToInvoice(uow, clock)


@pytest.fixture
def company_id() -> uuid.UUID:
    return _COMPANY_ID


@pytest.fixture
def client_id() -> uuid.UUID:
    return _CLIENT_ID


@pytest.fixture
def make_draft_invoice(
    create_invoice_uc: CreateInvoice,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> Callable[..., Awaitable[CreateInvoiceResult]]:
    """Async callable that creates and persists a DRAFT invoice.

    Returns the ``CreateInvoiceResult``. Callers may override ``company_id`` to
    set up multi-tenancy scenarios, or pass custom ``lines``.
    """

    async def _make(
        *,
        company: uuid.UUID | None = None,
        lines: tuple[LineItemInput, ...] | None = None,
    ) -> CreateInvoiceResult:
        if lines is None:
            lines = (
                LineItemInput(
                    description="Consulting",
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    vat_rate=VatRate.STANDARD,
                ),
            )
        cmd = CreateInvoiceCommand(
            company_id=company if company is not None else company_id,
            client_id=client_id,
            issue_date=_ISSUE_DATE,
            due_date=_DUE_DATE,
            lines=lines,
        )
        return await create_invoice_uc.execute(cmd)

    return _make


@pytest.fixture
def make_draft_quote(
    create_quote_uc: CreateQuote,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> Callable[..., Awaitable[CreateQuoteResult]]:
    """Async callable that creates and persists a DRAFT quote.

    Returns the ``CreateQuoteResult``.
    """

    async def _make(
        *,
        company: uuid.UUID | None = None,
        lines: tuple[LineItemInput, ...] | None = None,
    ) -> CreateQuoteResult:
        if lines is None:
            lines = (
                LineItemInput(
                    description="Consulting",
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    vat_rate=VatRate.STANDARD,
                ),
            )
        cmd = CreateQuoteCommand(
            company_id=company if company is not None else company_id,
            client_id=client_id,
            issue_date=_ISSUE_DATE,
            valid_until=_VALID_UNTIL,
            lines=lines,
        )
        return await create_quote_uc.execute(cmd)

    return _make
