from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.shared.errors import InvalidDiscount

# ---------------------------------------------------------------------------
# InvoiceStatus / QuoteStatus
# ---------------------------------------------------------------------------


def test_invoice_status_members_and_values() -> None:
    assert {m.name: m.value for m in InvoiceStatus} == {
        "DRAFT": "draft",
        "SENT": "sent",
        "PAID": "paid",
        "OVERDUE": "overdue",
        "CANCELLED": "cancelled",
    }


def test_invoice_status_has_no_extra_members() -> None:
    assert len(InvoiceStatus) == 5


def test_quote_status_members_and_values() -> None:
    assert {m.name: m.value for m in QuoteStatus} == {
        "DRAFT": "draft",
        "SENT": "sent",
        "ACCEPTED": "accepted",
        "REJECTED": "rejected",
        "EXPIRED": "expired",
    }


def test_quote_status_has_no_extra_members() -> None:
    assert len(QuoteStatus) == 5


def test_invoice_and_quote_status_members_are_distinct() -> None:
    # Shared string values ("draft", "sent") must not make members equal.
    assert InvoiceStatus.DRAFT != QuoteStatus.DRAFT
    assert InvoiceStatus.SENT != QuoteStatus.SENT


# ---------------------------------------------------------------------------
# DiscountType
# ---------------------------------------------------------------------------


def test_discount_type_members() -> None:
    assert DiscountType.PERCENTAGE.value == "percentage"
    assert DiscountType.FIXED.value == "fixed"


# ---------------------------------------------------------------------------
# DiscountSpec — valid construction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [Decimal("0"), Decimal("10"), Decimal("100")])
def test_valid_percentage_constructs(value: Decimal) -> None:
    spec = DiscountSpec(DiscountType.PERCENTAGE, value)
    assert spec.value == value


@pytest.mark.parametrize("value", [Decimal("0"), Decimal("50")])
def test_valid_fixed_constructs(value: Decimal) -> None:
    spec = DiscountSpec(DiscountType.FIXED, value)
    assert spec.value == value


# ---------------------------------------------------------------------------
# DiscountSpec — validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [Decimal("100.01"), Decimal("101"), Decimal("200")])
def test_percentage_above_100_raises(value: Decimal) -> None:
    with pytest.raises(InvalidDiscount, match=r"Percentage discount must be in"):
        DiscountSpec(DiscountType.PERCENTAGE, value)


@pytest.mark.parametrize("value", [Decimal("-0.01"), Decimal("-1"), Decimal("-100")])
def test_percentage_below_0_raises(value: Decimal) -> None:
    with pytest.raises(InvalidDiscount, match=r"Percentage discount must be in"):
        DiscountSpec(DiscountType.PERCENTAGE, value)


@pytest.mark.parametrize("value", [Decimal("-0.01"), Decimal("-1"), Decimal("-50")])
def test_fixed_below_0_raises(value: Decimal) -> None:
    with pytest.raises(InvalidDiscount, match=r"Fixed discount must be non-negative"):
        DiscountSpec(DiscountType.FIXED, value)


def test_discount_spec_is_frozen() -> None:
    spec = DiscountSpec(DiscountType.PERCENTAGE, Decimal("10"))
    with pytest.raises(FrozenInstanceError):
        spec.value = Decimal("20")  # type: ignore[misc]


def test_discount_spec_equality_by_value() -> None:
    a = DiscountSpec(DiscountType.FIXED, Decimal("25"))
    b = DiscountSpec(DiscountType.FIXED, Decimal("25"))
    assert a == b


def test_discount_spec_inequality_on_type() -> None:
    a = DiscountSpec(DiscountType.FIXED, Decimal("25"))
    b = DiscountSpec(DiscountType.PERCENTAGE, Decimal("25"))
    assert a != b


# ---------------------------------------------------------------------------
# DocumentNumber
# ---------------------------------------------------------------------------


def test_document_number_str_format() -> None:
    assert str(DocumentNumber("INV", 2026, 7)) == "INV-2026-0007"


def test_document_number_repr() -> None:
    assert repr(DocumentNumber("INV", 2026, 7)) == "DocumentNumber('INV-2026-0007')"


@pytest.mark.parametrize(
    ("sequence", "expected"),
    [(1, "INV-2026-0001"), (42, "INV-2026-0042"), (9999, "INV-2026-9999")],
)
def test_document_number_zero_padding(sequence: int, expected: str) -> None:
    assert str(DocumentNumber("INV", 2026, sequence)) == expected


def test_document_number_is_frozen() -> None:
    number = DocumentNumber("INV", 2026, 1)
    with pytest.raises(FrozenInstanceError):
        number.sequence = 2  # type: ignore[misc]


def test_document_number_equality_by_value() -> None:
    assert DocumentNumber("INV", 2026, 1) == DocumentNumber("INV", 2026, 1)


def test_document_number_inequality() -> None:
    assert DocumentNumber("INV", 2026, 1) != DocumentNumber("QTE", 2026, 1)
