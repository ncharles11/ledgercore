"""Tests for the ``CreateQuote`` use case — covering every path in ``execute``."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

import pytest

from ledgercore.application.quotes.create_quote import (
    CreateQuote,
    CreateQuoteCommand,
    LineItemInput,
)
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    QuoteStatus,
)
from ledgercore.domain.shared.errors import InvalidAmount
from ledgercore.domain.shared.vat import VatRate

from tests.unit.application.fakes import FakeUoW

_ISSUE_DATE = datetime.date(2026, 6, 14)
_VALID_UNTIL = datetime.date(2026, 7, 14)


def _command(
    *,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
    lines: tuple[LineItemInput, ...],
    global_discount: DiscountSpec | None = None,
    notes: str = "",
    valid_until: datetime.date = _VALID_UNTIL,
) -> CreateQuoteCommand:
    return CreateQuoteCommand(
        company_id=company_id,
        client_id=client_id,
        issue_date=_ISSUE_DATE,
        valid_until=valid_until,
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
    create_quote_uc: CreateQuote,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id, client_id=client_id, lines=(_standard_line(),)
    )

    result = await create_quote_uc.execute(cmd)

    assert result.status == "draft"
    assert isinstance(result.quote_id, uuid.UUID)
    assert uow.committed is True
    assert uow.rolled_back is False


async def test_quote_uses_valid_until_date(
    create_quote_uc: CreateQuote,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    expiry = datetime.date(2026, 9, 1)
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(),),
        valid_until=expiry,
    )

    result = await create_quote_uc.execute(cmd)

    stored = await uow.quotes.get(result.quote_id)
    assert stored is not None
    assert stored.valid_until == expiry


async def test_zero_quantity_raises_invalid_amount_and_no_commit(
    create_quote_uc: CreateQuote,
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
        await create_quote_uc.execute(cmd)

    assert uow.committed is False


async def test_blank_description_raises_value_error_and_no_commit(
    create_quote_uc: CreateQuote,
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
        await create_quote_uc.execute(cmd)

    assert uow.committed is False


async def test_persisted_quote_starts_in_draft_with_no_number(
    create_quote_uc: CreateQuote,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    cmd = _command(
        company_id=company_id, client_id=client_id, lines=(_standard_line(),)
    )

    result = await create_quote_uc.execute(cmd)

    stored = await uow.quotes.get(result.quote_id)
    assert stored is not None
    assert stored.status is QuoteStatus.DRAFT
    assert stored.number is None


async def test_multi_line_quote_persists_all_lines(
    create_quote_uc: CreateQuote,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    lines = (
        _standard_line(description="Line A"),
        _standard_line(description="Line B", unit_price="50.00"),
    )
    cmd = _command(company_id=company_id, client_id=client_id, lines=lines)

    result = await create_quote_uc.execute(cmd)

    stored = await uow.quotes.get(result.quote_id)
    assert stored is not None
    assert len(stored.lines) == 2


async def test_notes_and_global_discount_preserved(
    create_quote_uc: CreateQuote,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    discount = DiscountSpec(DiscountType.FIXED, Decimal("25.00"))
    cmd = _command(
        company_id=company_id,
        client_id=client_id,
        lines=(_standard_line(),),
        global_discount=discount,
        notes="Quote note",
    )

    result = await create_quote_uc.execute(cmd)

    stored = await uow.quotes.get(result.quote_id)
    assert stored is not None
    assert stored.notes == "Quote note"
    assert stored.global_discount == discount
