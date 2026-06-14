from __future__ import annotations

import datetime
import uuid
from collections.abc import Callable
from decimal import Decimal

import pytest

from ledgercore.domain.documents.entities import Invoice, LineItem, Quote
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate

# Stable UUIDs so equality / message-matching assertions are deterministic.
_LINE_ID = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
_INVOICE_ID = uuid.UUID("00000000-0000-0000-0000-0000000000b1")
_QUOTE_ID = uuid.UUID("00000000-0000-0000-0000-0000000000c1")
_COMPANY_ID = uuid.UUID("00000000-0000-0000-0000-0000000000d1")
_CLIENT_ID = uuid.UUID("00000000-0000-0000-0000-0000000000e1")


@pytest.fixture
def make_line_item() -> Callable[..., LineItem]:
    """Return a factory that builds a ``LineItem`` with overridable defaults."""

    def _make(
        *,
        description: str = "Consulting",
        quantity: Decimal = Decimal("1"),
        unit_price: Money | None = None,
        vat_rate: VatRate = VatRate.STANDARD,
        discount: DiscountSpec | None = None,
    ) -> LineItem:
        return LineItem(
            id=_LINE_ID,
            description=description,
            quantity=quantity,
            unit_price=unit_price if unit_price is not None else Money.of("100"),
            vat_rate=vat_rate,
            discount=discount,
        )

    return _make


@pytest.fixture
def draft_invoice(make_line_item: Callable[..., LineItem]) -> Invoice:
    """A DRAFT invoice with one standard-rate line at 100.00 EUR."""
    return Invoice(
        id=_INVOICE_ID,
        company_id=_COMPANY_ID,
        client_id=_CLIENT_ID,
        lines=(make_line_item(),),
        issue_date=datetime.date(2026, 1, 1),
        due_date=datetime.date(2026, 1, 31),
        status=InvoiceStatus.DRAFT,
    )


@pytest.fixture
def draft_quote(make_line_item: Callable[..., LineItem]) -> Quote:
    """A DRAFT quote with one standard-rate line at 100.00 EUR."""
    return Quote(
        id=_QUOTE_ID,
        company_id=_COMPANY_ID,
        client_id=_CLIENT_ID,
        lines=(make_line_item(),),
        issue_date=datetime.date(2026, 1, 1),
        valid_until=datetime.date(2026, 1, 31),
        status=QuoteStatus.DRAFT,
    )


@pytest.fixture
def doc_number() -> DocumentNumber:
    """A canonical ``DocumentNumber`` for SENT transitions."""
    return DocumentNumber("INV", 2026, 1)
