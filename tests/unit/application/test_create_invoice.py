"""Tests for the ``CreateInvoice`` use case — covering every path in ``execute``."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

import pytest

from ledgercore.application.invoices.create_invoice import (
    CreateInvoice,
    CreateInvoiceCommand,
    LineItemInput,
)
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    InvoiceStatus,
)
from ledgercore.domain.shared.errors import InvalidAmount
from ledgercore.domain.shared.vat import VatRate

from tests.unit.application.fakes import FakeUoW

_ISSUE_DATE = datetime.date(2026, 6, 14)
_DUE_DATE = datetime.date(2026, 7, 14)


def _command(
    *,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
    lines: tuple[LineItemInput, ...],
    global_discount: DiscountSpec | None = None,
    notes: str = "",
) -> CreateInvoiceCommand:
    return CreateInvoiceCommand(
        company_id=company_id,
        client_id=client_id,
        issue_date=_ISSUE_DATE,
        due_date=_DUE_DATE,
        lines=lines,
        global_discount=global_discount,
        notes=notes,
    )


def _standard_line(
    *, description: str = "Consulting", quantity: str = "1", unit_price: str = "100.00"
) -> LineItemInput:
    return LineItemInput(
        description=description,
        quantity=Decimal(quantity),
        unit_price=Decimal(unit_price),
        vat_rate=VatRate.STANDARD,
    )


async def test_happy_path_returns_draft_and_commits(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id, client_id=client_id, lines=(_standard_line(),)
    )

    result = await create_invoice_uc.execute(cmd)

    assert result.status == "draft"
    assert isinstance(result.invoice_id, uuid.UUID)
    assert uow.committed is True
    assert uow.rolled_back is False


async def test_multi_line_invoice_persists_all_lines(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    lines = (
        _standard_line(description="Standard work"),
        LineItemInput(
            description="Reduced work",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            vat_rate=VatRate.REDUCED,
        ),
    )
    cmd = _command(company_id=company_id, client_id=client_id, lines=lines)

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    assert len(stored.lines) == 2
    assert {li.vat_rate for li in stored.lines} == {VatRate.STANDARD, VatRate.REDUCED}


async def test_global_discount_is_persisted(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    discount = DiscountSpec(DiscountType.PERCENTAGE, Decimal("10"))
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(),),
        global_discount=discount,
    )

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    assert stored.global_discount == discount


async def test_zero_quantity_raises_invalid_amount_and_no_commit(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(quantity="0"),),
    )

    with pytest.raises(InvalidAmount, match="quantity must be strictly positive"):
        await create_invoice_uc.execute(cmd)

    assert uow.committed is False


async def test_blank_description_raises_value_error_and_no_commit(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(description="   "),),
    )

    with pytest.raises(ValueError, match="description cannot be blank"):
        await create_invoice_uc.execute(cmd)

    assert uow.committed is False


async def test_negative_unit_price_raises_invalid_amount_and_no_commit(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(unit_price="-1.00"),),
    )

    with pytest.raises(InvalidAmount, match="unit_price cannot be negative"):
        await create_invoice_uc.execute(cmd)

    assert uow.committed is False


async def test_persisted_invoice_starts_in_draft(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id, client_id=client_id, lines=(_standard_line(),)
    )

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    assert stored.status is InvoiceStatus.DRAFT


async def test_persisted_invoice_has_no_number(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id, client_id=client_id, lines=(_standard_line(),)
    )

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    assert stored.number is None


async def test_line_ids_are_fresh_and_distinct(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    lines = (
        _standard_line(description="Line A"),
        _standard_line(description="Line B"),
    )
    cmd = _command(company_id=company_id, client_id=client_id, lines=lines)

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    line_ids = [li.id for li in stored.lines]
    assert len(set(line_ids)) == 2
    assert stored.id not in line_ids


async def test_notes_are_preserved(
    create_invoice_uc: CreateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(),),
        notes="Test note",
    )

    result = await create_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(result.invoice_id)
    assert stored is not None
    assert stored.notes == "Test note"
