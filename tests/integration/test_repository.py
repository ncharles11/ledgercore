"""Integration tests — ORM mappers + concrete repositories.

Uses an async SQLite in-memory database (``async_session`` fixture from
conftest.py).  No PostgreSQL instance required.

Coverage:
- Invoice / Quote save → get roundtrip (all fields preserved)
- Idempotent upsert (second save reflects the mutated entity)
- ``list_by_company`` with status / client_id filters and pagination
- ``find_overdue`` returns only SENT invoices past the due date
- ``SqlAlchemyUnitOfWork`` rolls back automatically on exception
"""
from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.domain.documents.entities import Invoice, LineItem, Quote
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.infrastructure.db.repositories import (
    SqlAlchemyInvoiceRepo,
    SqlAlchemyQuoteRepo,
)
from ledgercore.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_COMPANY = uuid.uuid4()
_CLIENT = uuid.uuid4()


def _line(
    *,
    description: str = "Consulting",
    quantity: str = "2",
    unit_price: str = "100.00",
    vat_rate: VatRate = VatRate.STANDARD,
    discount: DiscountSpec | None = None,
) -> LineItem:
    return LineItem(
        id=uuid.uuid4(),
        description=description,
        quantity=Decimal(quantity),
        unit_price=Money.of(Decimal(unit_price), "EUR"),
        vat_rate=vat_rate,
        discount=discount,
    )


def _invoice(
    *,
    company_id: uuid.UUID = _COMPANY,
    client_id: uuid.UUID = _CLIENT,
    status: InvoiceStatus = InvoiceStatus.DRAFT,
    due_date: datetime.date = datetime.date(2026, 3, 15),
    number: DocumentNumber | None = None,
    global_discount: DiscountSpec | None = None,
    notes: str = "",
) -> Invoice:
    return Invoice(
        id=uuid.uuid4(),
        company_id=company_id,
        client_id=client_id,
        lines=(_line(),),
        issue_date=datetime.date(2026, 1, 15),
        due_date=due_date,
        status=status,
        number=number,
        global_discount=global_discount,
        notes=notes,
    )


def _quote(
    *,
    company_id: uuid.UUID = _COMPANY,
    client_id: uuid.UUID = _CLIENT,
    status: QuoteStatus = QuoteStatus.DRAFT,
) -> Quote:
    return Quote(
        id=uuid.uuid4(),
        company_id=company_id,
        client_id=client_id,
        lines=(_line(),),
        issue_date=datetime.date(2026, 1, 15),
        valid_until=datetime.date(2026, 2, 15),
        status=status,
    )


# ---------------------------------------------------------------------------
# Invoice roundtrip
# ---------------------------------------------------------------------------

pytestmark = pytest.mark.integration


async def test_invoice_save_and_get(async_session: AsyncSession) -> None:
    """All Invoice fields survive a save → get roundtrip."""
    repo = SqlAlchemyInvoiceRepo(async_session)
    number = DocumentNumber(prefix="INV", year=2026, sequence=1)
    discount = DiscountSpec(type=DiscountType.PERCENTAGE, value=Decimal("10"))
    inv = _invoice(
        status=InvoiceStatus.SENT,
        number=number,
        global_discount=discount,
        notes="Test notes",
    )

    await repo.save(inv)
    await async_session.commit()

    loaded = await repo.get(inv.id)

    assert loaded is not None
    assert loaded.id == inv.id
    assert loaded.company_id == inv.company_id
    assert loaded.client_id == inv.client_id
    assert loaded.status is InvoiceStatus.SENT
    assert loaded.number == number
    assert str(loaded.number) == "INV-2026-0001"
    assert loaded.notes == "Test notes"
    assert loaded.global_discount == discount
    # Line preserved
    assert len(loaded.lines) == 1
    assert loaded.lines[0].description == "Consulting"
    assert loaded.lines[0].quantity == Decimal("2")
    assert loaded.lines[0].unit_price == Money.of(Decimal("100.00"), "EUR")
    assert loaded.lines[0].vat_rate is VatRate.STANDARD


async def test_invoice_upsert_updates_in_place(async_session: AsyncSession) -> None:
    """Second save of the same invoice.id reflects the new field values."""
    repo = SqlAlchemyInvoiceRepo(async_session)
    inv = _invoice(status=InvoiceStatus.DRAFT)
    await repo.save(inv)
    await async_session.commit()

    # Transition to SENT: build new frozen entity (immutable domain pattern)
    import dataclasses

    from ledgercore.domain.documents.state_machine import transition_invoice

    number = DocumentNumber("INV", 2026, 1)
    sent = transition_invoice(inv, InvoiceStatus.SENT, number=number)
    await repo.save(sent)
    await async_session.commit()

    loaded = await repo.get(inv.id)
    assert loaded is not None
    assert loaded.status is InvoiceStatus.SENT
    assert loaded.number == number


async def test_invoice_with_line_discount(async_session: AsyncSession) -> None:
    """Per-line DiscountSpec is persisted and reconstructed correctly."""
    repo = SqlAlchemyInvoiceRepo(async_session)
    disc = DiscountSpec(type=DiscountType.FIXED, value=Decimal("5.00"))
    inv = Invoice(
        id=uuid.uuid4(),
        company_id=_COMPANY,
        client_id=_CLIENT,
        lines=(_line(discount=disc),),
        issue_date=datetime.date(2026, 1, 15),
        due_date=datetime.date(2026, 2, 15),
    )
    await repo.save(inv)
    await async_session.commit()

    loaded = await repo.get(inv.id)
    assert loaded is not None
    assert loaded.lines[0].discount == disc


async def test_invoice_get_returns_none_for_unknown_id(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    result = await repo.get(uuid.uuid4())
    assert result is None


# ---------------------------------------------------------------------------
# list_by_company
# ---------------------------------------------------------------------------


async def test_list_by_company_returns_all(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    for _ in range(3):
        await repo.save(_invoice())
    await async_session.commit()

    results = await repo.list_by_company(_COMPANY)
    assert len(results) == 3


async def test_list_by_company_filters_by_status(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    await repo.save(_invoice(status=InvoiceStatus.DRAFT))
    await repo.save(_invoice(status=InvoiceStatus.SENT))
    await repo.save(_invoice(status=InvoiceStatus.PAID))
    await async_session.commit()

    drafts = await repo.list_by_company(_COMPANY, status=InvoiceStatus.DRAFT)
    assert len(drafts) == 1
    assert drafts[0].status is InvoiceStatus.DRAFT


async def test_list_by_company_filters_by_client(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    other_client = uuid.uuid4()
    await repo.save(_invoice(client_id=_CLIENT))
    await repo.save(_invoice(client_id=other_client))
    await async_session.commit()

    results = await repo.list_by_company(_COMPANY, client_id=other_client)
    assert len(results) == 1
    assert results[0].client_id == other_client


async def test_list_by_company_pagination(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    for _ in range(5):
        await repo.save(_invoice())
    await async_session.commit()

    page1 = await repo.list_by_company(_COMPANY, offset=0, limit=2)
    page2 = await repo.list_by_company(_COMPANY, offset=2, limit=2)
    page3 = await repo.list_by_company(_COMPANY, offset=4, limit=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert len(page3) == 1
    # No duplicates across pages
    ids = [i.id for i in page1 + page2 + page3]
    assert len(ids) == len(set(ids))


async def test_list_by_company_excludes_other_companies(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    other_company = uuid.uuid4()
    await repo.save(_invoice(company_id=_COMPANY))
    await repo.save(_invoice(company_id=other_company))
    await async_session.commit()

    results = await repo.list_by_company(_COMPANY)
    assert all(i.company_id == _COMPANY for i in results)
    assert len(results) == 1


# ---------------------------------------------------------------------------
# find_overdue
# ---------------------------------------------------------------------------


async def test_find_overdue_returns_sent_past_due(async_session: AsyncSession) -> None:
    repo = SqlAlchemyInvoiceRepo(async_session)
    overdue = _invoice(status=InvoiceStatus.SENT, due_date=datetime.date(2026, 1, 1))
    not_yet_due = _invoice(status=InvoiceStatus.SENT, due_date=datetime.date(2026, 12, 31))
    draft = _invoice(status=InvoiceStatus.DRAFT, due_date=datetime.date(2026, 1, 1))
    for inv in (overdue, not_yet_due, draft):
        await repo.save(inv)
    await async_session.commit()

    results = await repo.find_overdue(_COMPANY, due_before=datetime.date(2026, 6, 1))
    assert len(results) == 1
    assert results[0].id == overdue.id


# ---------------------------------------------------------------------------
# Quote roundtrip
# ---------------------------------------------------------------------------


async def test_quote_save_and_get(async_session: AsyncSession) -> None:
    """Quote fields survive a save → get roundtrip."""
    repo = SqlAlchemyQuoteRepo(async_session)
    q = _quote(status=QuoteStatus.ACCEPTED)
    await repo.save(q)
    await async_session.commit()

    loaded = await repo.get(q.id)
    assert loaded is not None
    assert loaded.id == q.id
    assert loaded.status is QuoteStatus.ACCEPTED
    assert loaded.valid_until == datetime.date(2026, 2, 15)
    assert len(loaded.lines) == 1


async def test_quote_get_returns_none_for_unknown(async_session: AsyncSession) -> None:
    repo = SqlAlchemyQuoteRepo(async_session)
    assert await repo.get(uuid.uuid4()) is None


# ---------------------------------------------------------------------------
# UnitOfWork — rollback on exception
# ---------------------------------------------------------------------------


async def test_uow_rolls_back_on_exception(async_session: AsyncSession) -> None:
    """UoW __aexit__ rolls back automatically when an exception is raised."""
    uow = SqlAlchemyUnitOfWork(async_session)
    inv = _invoice()

    with pytest.raises(RuntimeError, match="boom"):
        async with uow:
            await uow.invoices.save(inv)
            raise RuntimeError("boom")

    # After the rollback the invoice must not exist in the DB.
    repo = SqlAlchemyInvoiceRepo(async_session)
    assert await repo.get(inv.id) is None


async def test_uow_commits_on_happy_path(async_session: AsyncSession) -> None:
    """Explicit commit inside UoW makes the entity visible after the block."""
    uow = SqlAlchemyUnitOfWork(async_session)
    inv = _invoice()

    async with uow:
        await uow.invoices.save(inv)
        await uow.commit()

    repo = SqlAlchemyInvoiceRepo(async_session)
    assert await repo.get(inv.id) is not None
