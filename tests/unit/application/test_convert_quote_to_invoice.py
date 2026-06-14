"""Tests for ``ConvertQuoteToInvoice`` — covering every path in ``execute``."""

from __future__ import annotations

import dataclasses
import datetime
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest

from ledgercore.application.errors import QuoteNotConvertible, QuoteNotFound
from ledgercore.application.quotes.convert_quote_to_invoice import (
    ConvertQuoteToInvoice,
    ConvertQuoteToInvoiceCommand,
)
from ledgercore.application.quotes.create_quote import CreateQuoteResult
from ledgercore.domain.documents.entities import Quote
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.shared.errors import PermissionDenied
from ledgercore.domain.shared.vat import VatRate

from tests.unit.application.fakes import FIXED_DATE, FakeUoW

_OTHER_COMPANY_ID = uuid.UUID("00000000-0000-0000-0000-0000000000ff")
_DUE_DATE = datetime.date(2026, 8, 1)


async def _accept_quote(uow: FakeUoW, quote_id: uuid.UUID) -> Quote:
    """Force a persisted quote into ACCEPTED status and return it."""
    stored = await uow.quotes.get(quote_id)
    assert stored is not None
    accepted = dataclasses.replace(stored, status=QuoteStatus.ACCEPTED)
    await uow.quotes.save(accepted)
    return accepted


async def test_happy_path_creates_draft_invoice_and_commits(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    await _accept_quote(uow, quote_result.quote_id)
    uow.committed = False
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    assert result.status == "draft"
    assert uow.committed is True
    stored_invoice = await uow.invoices.get(result.invoice_id)
    assert stored_invoice is not None
    assert stored_invoice.status is InvoiceStatus.DRAFT


async def test_quote_not_found_raises_and_no_commit(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
) -> None:
    missing_id = uuid.UUID("00000000-0000-0000-0000-0000000bbbbb")
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=missing_id, company_id=company_id, due_date=_DUE_DATE
    )

    with pytest.raises(QuoteNotFound, match=str(missing_id)):
        await convert_quote_uc.execute(cmd)

    assert uow.committed is False
    assert uow.rolled_back is True


async def test_wrong_company_raises_permission_denied(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    await _accept_quote(uow, quote_result.quote_id)
    uow.committed = False
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id,
        company_id=_OTHER_COMPANY_ID,
        due_date=_DUE_DATE,
    )

    with pytest.raises(PermissionDenied, match="does not belong to company"):
        await convert_quote_uc.execute(cmd)

    assert uow.committed is False


@pytest.mark.parametrize(
    "status",
    [QuoteStatus.DRAFT, QuoteStatus.SENT, QuoteStatus.REJECTED],
)
async def test_non_accepted_quote_raises_not_convertible(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
    status: QuoteStatus,
) -> None:
    quote_result = await make_draft_quote()
    stored = await uow.quotes.get(quote_result.quote_id)
    assert stored is not None
    await uow.quotes.save(dataclasses.replace(stored, status=status))
    uow.committed = False
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    with pytest.raises(QuoteNotConvertible) as exc_info:
        await convert_quote_uc.execute(cmd)

    assert exc_info.value.current_status == status.value
    assert uow.committed is False


async def test_snapshot_line_ids_are_fresh_and_disjoint(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    quote = await _accept_quote(uow, quote_result.quote_id)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    quote_line_ids = {li.id for li in quote.lines}
    invoice_line_ids = {li.id for li in invoice.lines}
    assert quote_line_ids.isdisjoint(invoice_line_ids)


async def test_snapshot_line_data_is_preserved(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    from ledgercore.application.quotes.create_quote import LineItemInput

    discount = DiscountSpec(DiscountType.PERCENTAGE, Decimal("5"))
    lines = (
        LineItemInput(
            description="Bespoke work",
            quantity=Decimal("3"),
            unit_price=Decimal("80.00"),
            vat_rate=VatRate.INTERMEDIATE,
            discount=discount,
        ),
    )
    quote_result = await make_draft_quote(lines=lines)
    quote = await _accept_quote(uow, quote_result.quote_id)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    src = quote.lines[0]
    copy = invoice.lines[0]
    assert copy.description == src.description
    assert copy.quantity == src.quantity
    assert copy.unit_price == src.unit_price
    assert copy.vat_rate == src.vat_rate
    assert copy.discount == src.discount


async def test_due_date_is_set_from_command(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    await _accept_quote(uow, quote_result.quote_id)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    assert invoice.due_date == _DUE_DATE


async def test_issue_date_is_set_from_clock(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    await _accept_quote(uow, quote_result.quote_id)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    assert invoice.issue_date == FIXED_DATE


async def test_global_discount_and_notes_carried_over(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    stored = await uow.quotes.get(quote_result.quote_id)
    assert stored is not None
    discount = DiscountSpec(DiscountType.PERCENTAGE, Decimal("15"))
    accepted = dataclasses.replace(
        stored,
        status=QuoteStatus.ACCEPTED,
        global_discount=discount,
        notes="Carry me over",
    )
    await uow.quotes.save(accepted)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    assert invoice.global_discount == discount
    assert invoice.notes == "Carry me over"


async def test_company_and_client_carried_from_quote(
    convert_quote_uc: ConvertQuoteToInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
    make_draft_quote: Callable[..., Awaitable[CreateQuoteResult]],
) -> None:
    quote_result = await make_draft_quote()
    quote = await _accept_quote(uow, quote_result.quote_id)
    cmd = ConvertQuoteToInvoiceCommand(
        quote_id=quote_result.quote_id, company_id=company_id, due_date=_DUE_DATE
    )

    result = await convert_quote_uc.execute(cmd)

    invoice = await uow.invoices.get(result.invoice_id)
    assert invoice is not None
    assert invoice.company_id == quote.company_id
    assert invoice.client_id == quote.client_id
