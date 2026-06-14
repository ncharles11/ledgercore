from __future__ import annotations

import datetime
import uuid
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from ledgercore.domain.documents.entities import (
    CreditNote,
    Invoice,
    LineItem,
    Quote,
)
from ledgercore.domain.documents.value_objects import InvoiceStatus, QuoteStatus
from ledgercore.domain.shared.errors import InvalidAmount
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate

_ID = uuid.UUID("00000000-0000-0000-0000-0000000000ff")


# ---------------------------------------------------------------------------
# LineItem
# ---------------------------------------------------------------------------


def test_line_item_happy_path(make_line_item: Callable[..., LineItem]) -> None:
    line = make_line_item(
        description="Audit",
        quantity=Decimal("3"),
        unit_price=Money.of("50"),
        vat_rate=VatRate.INTERMEDIATE,
    )
    assert line.description == "Audit"
    assert line.quantity == Decimal("3")
    assert line.unit_price == Money.of("50")
    assert line.vat_rate is VatRate.INTERMEDIATE


def test_line_item_discount_defaults_to_none(
    make_line_item: Callable[..., LineItem],
) -> None:
    assert make_line_item().discount is None


def test_line_item_zero_quantity_raises(
    make_line_item: Callable[..., LineItem],
) -> None:
    with pytest.raises(InvalidAmount, match=r"quantity must be strictly positive"):
        make_line_item(quantity=Decimal("0"))


def test_line_item_negative_quantity_raises(
    make_line_item: Callable[..., LineItem],
) -> None:
    with pytest.raises(InvalidAmount, match=r"quantity must be strictly positive"):
        make_line_item(quantity=Decimal("-1"))


def test_line_item_negative_unit_price_raises(
    make_line_item: Callable[..., LineItem],
) -> None:
    with pytest.raises(InvalidAmount, match=r"unit_price cannot be negative"):
        make_line_item(unit_price=Money.of("-1"))


@pytest.mark.parametrize("description", ["", "   ", "\t", "\n"])
def test_line_item_blank_description_raises(
    make_line_item: Callable[..., LineItem], description: str
) -> None:
    with pytest.raises(ValueError, match=r"description cannot be blank"):
        make_line_item(description=description)


def test_line_item_is_frozen(make_line_item: Callable[..., LineItem]) -> None:
    line = make_line_item()
    with pytest.raises(FrozenInstanceError):
        line.description = "changed"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------


def test_invoice_defaults(draft_invoice: Invoice) -> None:
    assert draft_invoice.status is InvoiceStatus.DRAFT
    assert draft_invoice.number is None
    assert draft_invoice.global_discount is None
    assert draft_invoice.notes == ""


def test_invoice_draft_is_not_frozen(draft_invoice: Invoice) -> None:
    assert draft_invoice.is_frozen is False


@pytest.mark.parametrize(
    "status",
    [
        InvoiceStatus.SENT,
        InvoiceStatus.PAID,
        InvoiceStatus.OVERDUE,
        InvoiceStatus.CANCELLED,
    ],
)
def test_invoice_non_draft_is_frozen(
    draft_invoice: Invoice, status: InvoiceStatus
) -> None:
    import dataclasses

    invoice = dataclasses.replace(draft_invoice, status=status)
    assert invoice.is_frozen is True


def test_invoice_currency_from_first_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    invoice = Invoice(
        id=_ID,
        company_id=_ID,
        client_id=_ID,
        lines=(make_line_item(unit_price=Money.of("10", "USD")),),
        issue_date=datetime.date(2026, 1, 1),
        due_date=datetime.date(2026, 1, 31),
    )
    assert invoice.currency == "USD"


def test_invoice_currency_empty_lines_defaults_eur() -> None:
    invoice = Invoice(
        id=_ID,
        company_id=_ID,
        client_id=_ID,
        lines=(),
        issue_date=datetime.date(2026, 1, 1),
        due_date=datetime.date(2026, 1, 31),
    )
    assert invoice.currency == "EUR"


def test_invoice_is_frozen_dataclass(draft_invoice: Invoice) -> None:
    with pytest.raises(FrozenInstanceError):
        draft_invoice.status = InvoiceStatus.SENT  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Quote
# ---------------------------------------------------------------------------


def test_quote_defaults(draft_quote: Quote) -> None:
    assert draft_quote.status is QuoteStatus.DRAFT
    assert draft_quote.number is None
    assert draft_quote.global_discount is None
    assert draft_quote.notes == ""


def test_quote_draft_is_not_frozen(draft_quote: Quote) -> None:
    assert draft_quote.is_frozen is False


@pytest.mark.parametrize(
    "status",
    [
        QuoteStatus.SENT,
        QuoteStatus.ACCEPTED,
        QuoteStatus.REJECTED,
        QuoteStatus.EXPIRED,
    ],
)
def test_quote_non_draft_is_frozen(draft_quote: Quote, status: QuoteStatus) -> None:
    import dataclasses

    quote = dataclasses.replace(draft_quote, status=status)
    assert quote.is_frozen is True


def test_quote_currency_from_first_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    quote = Quote(
        id=_ID,
        company_id=_ID,
        client_id=_ID,
        lines=(make_line_item(unit_price=Money.of("10", "USD")),),
        issue_date=datetime.date(2026, 1, 1),
        valid_until=datetime.date(2026, 1, 31),
    )
    assert quote.currency == "USD"


def test_quote_currency_empty_lines_defaults_eur() -> None:
    quote = Quote(
        id=_ID,
        company_id=_ID,
        client_id=_ID,
        lines=(),
        issue_date=datetime.date(2026, 1, 1),
        valid_until=datetime.date(2026, 1, 31),
    )
    assert quote.currency == "EUR"


def test_quote_has_valid_until_field(draft_quote: Quote) -> None:
    assert draft_quote.valid_until == datetime.date(2026, 1, 31)
    assert not hasattr(draft_quote, "due_date")


def test_quote_is_frozen_dataclass(draft_quote: Quote) -> None:
    with pytest.raises(FrozenInstanceError):
        draft_quote.status = QuoteStatus.SENT  # type: ignore[misc]


# ---------------------------------------------------------------------------
# CreditNote
# ---------------------------------------------------------------------------


def _credit_note(lines: tuple[LineItem, ...]) -> CreditNote:
    return CreditNote(
        id=_ID,
        company_id=_ID,
        client_id=_ID,
        original_invoice_id=uuid.UUID("00000000-0000-0000-0000-00000000aaaa"),
        lines=lines,
        issue_date=datetime.date(2026, 1, 1),
    )


def test_credit_note_stores_original_invoice_id(
    make_line_item: Callable[..., LineItem],
) -> None:
    note = _credit_note((make_line_item(),))
    assert note.original_invoice_id == uuid.UUID(
        "00000000-0000-0000-0000-00000000aaaa"
    )


def test_credit_note_has_no_status_field(
    make_line_item: Callable[..., LineItem],
) -> None:
    note = _credit_note((make_line_item(),))
    assert not hasattr(note, "status")


def test_credit_note_currency_from_first_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    note = _credit_note((make_line_item(unit_price=Money.of("10", "USD")),))
    assert note.currency == "USD"


def test_credit_note_currency_empty_lines_defaults_eur() -> None:
    assert _credit_note(()).currency == "EUR"


def test_credit_note_is_frozen(make_line_item: Callable[..., LineItem]) -> None:
    note = _credit_note((make_line_item(),))
    with pytest.raises(FrozenInstanceError):
        note.notes = "changed"  # type: ignore[misc]
