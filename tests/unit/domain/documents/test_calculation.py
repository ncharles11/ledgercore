from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest

from ledgercore.domain.documents.calculation import (
    LineTotal,
    compute_document_totals,
    compute_line_total,
)
from ledgercore.domain.documents.entities import LineItem
from ledgercore.domain.documents.value_objects import DiscountSpec, DiscountType
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate


def _eur(value: str) -> Money:
    return Money.of(value, "EUR")


# ---------------------------------------------------------------------------
# compute_line_total — happy paths
# ---------------------------------------------------------------------------


def test_line_total_integer_qty_standard_vat(
    make_line_item: Callable[..., LineItem],
) -> None:
    # 2 × 100.00 @ 20% → HT 200.00, VAT 40.00, TTC 240.00
    line = make_line_item(quantity=Decimal("2"), unit_price=_eur("100"))
    result = compute_line_total(line)
    assert result.subtotal_ht == _eur("200.00")
    assert result.net_ht == _eur("200.00")
    assert result.vat_amount == _eur("40.00")
    assert result.total_ttc == _eur("240.00")


def test_line_total_fractional_qty_intermediate_vat(
    make_line_item: Callable[..., LineItem],
) -> None:
    # 1.5 × 100.00 @ 10% → HT 150.00, VAT 15.00, TTC 165.00
    line = make_line_item(
        quantity=Decimal("1.5"),
        unit_price=_eur("100"),
        vat_rate=VatRate.INTERMEDIATE,
    )
    result = compute_line_total(line)
    assert result.subtotal_ht == _eur("150.00")
    assert result.vat_amount == _eur("15.00")
    assert result.total_ttc == _eur("165.00")


def test_line_total_rounding_half_up_applied(
    make_line_item: Callable[..., LineItem],
) -> None:
    # 3 × 33.333 → raw 99.999; Money rounds unit_price to 33.33 first, then
    # 33.33 × 3 = 99.99. VAT 99.99 × 0.20 = 19.998 → 20.00 (HALF_UP).
    line = make_line_item(quantity=Decimal("3"), unit_price=_eur("33.333"))
    result = compute_line_total(line)
    assert result.subtotal_ht == _eur("99.99")
    assert result.vat_amount == _eur("20.00")


@pytest.mark.parametrize(
    ("vat_rate", "expected_vat"),
    [
        (VatRate.STANDARD, "20.00"),
        (VatRate.INTERMEDIATE, "10.00"),
        (VatRate.REDUCED, "5.50"),
        (VatRate.ZERO, "0.00"),
    ],
)
def test_line_total_all_vat_rates(
    make_line_item: Callable[..., LineItem],
    vat_rate: VatRate,
    expected_vat: str,
) -> None:
    # net_ht = 100.00; vat_amount = 100.00 × rate
    line = make_line_item(unit_price=_eur("100"), vat_rate=vat_rate)
    result = compute_line_total(line)
    assert result.net_ht == _eur("100.00")
    assert result.vat_amount == _eur(expected_vat)


def test_line_total_vat_exempt(make_line_item: Callable[..., LineItem]) -> None:
    line = make_line_item(unit_price=_eur("100"), vat_rate=VatRate.ZERO)
    result = compute_line_total(line)
    assert result.vat_amount == Money.zero("EUR")
    assert result.total_ttc == result.net_ht


# ---------------------------------------------------------------------------
# compute_line_total — line discounts
# ---------------------------------------------------------------------------


def test_line_total_percentage_discount(
    make_line_item: Callable[..., LineItem],
) -> None:
    line = make_line_item(
        unit_price=_eur("100"),
        discount=DiscountSpec(DiscountType.PERCENTAGE, Decimal("10")),
    )
    result = compute_line_total(line)
    assert result.discount_amount == _eur("10.00")
    assert result.net_ht == _eur("90.00")


def test_line_total_percentage_discount_100(
    make_line_item: Callable[..., LineItem],
) -> None:
    line = make_line_item(
        unit_price=_eur("100"),
        discount=DiscountSpec(DiscountType.PERCENTAGE, Decimal("100")),
    )
    result = compute_line_total(line)
    assert result.net_ht == Money.zero("EUR")
    assert result.vat_amount == Money.zero("EUR")


def test_line_total_fixed_discount_below_subtotal(
    make_line_item: Callable[..., LineItem],
) -> None:
    line = make_line_item(
        unit_price=_eur("100"),
        discount=DiscountSpec(DiscountType.FIXED, Decimal("30")),
    )
    result = compute_line_total(line)
    assert result.discount_amount == _eur("30.00")
    assert result.net_ht == _eur("70.00")


def test_line_total_fixed_discount_equal_subtotal(
    make_line_item: Callable[..., LineItem],
) -> None:
    line = make_line_item(
        unit_price=_eur("100"),
        discount=DiscountSpec(DiscountType.FIXED, Decimal("100")),
    )
    result = compute_line_total(line)
    assert result.discount_amount == _eur("100.00")
    assert result.net_ht == Money.zero("EUR")


def test_line_total_fixed_discount_greater_than_subtotal_caps(
    make_line_item: Callable[..., LineItem],
) -> None:
    line = make_line_item(
        unit_price=_eur("100"),
        discount=DiscountSpec(DiscountType.FIXED, Decimal("250")),
    )
    result = compute_line_total(line)
    # Capped at the subtotal so net_ht never goes negative.
    assert result.discount_amount == _eur("100.00")
    assert result.net_ht == Money.zero("EUR")


@pytest.mark.parametrize(
    "discount",
    [
        None,
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("0")),
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("25")),
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("100")),
        DiscountSpec(DiscountType.FIXED, Decimal("40")),
        DiscountSpec(DiscountType.FIXED, Decimal("100")),
        DiscountSpec(DiscountType.FIXED, Decimal("500")),
    ],
)
def test_line_total_discount_round_trip_identity(
    make_line_item: Callable[..., LineItem],
    discount: DiscountSpec | None,
) -> None:
    line = make_line_item(unit_price=_eur("100"), discount=discount)
    result = compute_line_total(line)
    assert result.discount_amount + result.net_ht == result.subtotal_ht


@pytest.mark.parametrize(
    "discount",
    [
        None,
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("10")),
        DiscountSpec(DiscountType.FIXED, Decimal("40")),
    ],
)
def test_line_total_ttc_equals_net_plus_vat(
    make_line_item: Callable[..., LineItem],
    discount: DiscountSpec | None,
) -> None:
    line = make_line_item(unit_price=_eur("100"), discount=discount)
    result = compute_line_total(line)
    assert result.total_ttc == result.net_ht + result.vat_amount


# ---------------------------------------------------------------------------
# compute_document_totals — no global discount
# ---------------------------------------------------------------------------


def test_document_single_line_mirrors_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    lines = (make_line_item(unit_price=_eur("100")),)
    totals = compute_document_totals(lines)
    assert totals.lines_ht == _eur("100.00")
    assert totals.global_discount_amount == Money.zero("EUR")
    assert totals.net_ht == _eur("100.00")
    assert totals.total_vat == _eur("20.00")
    assert totals.total_ttc == _eur("120.00")


def test_document_two_lines_different_vat(
    make_line_item: Callable[..., LineItem],
) -> None:
    # Line A: 100.00 @ 20% → VAT 20.00; Line B: 200.00 @ 10% → VAT 20.00
    lines = (
        make_line_item(unit_price=_eur("100"), vat_rate=VatRate.STANDARD),
        make_line_item(unit_price=_eur("200"), vat_rate=VatRate.INTERMEDIATE),
    )
    totals = compute_document_totals(lines)
    assert totals.lines_ht == _eur("300.00")
    assert totals.total_vat == _eur("40.00")
    assert totals.total_ttc == _eur("340.00")


def test_document_empty_lines_all_zero() -> None:
    totals = compute_document_totals(())
    assert totals.lines_ht == Money.zero("EUR")
    assert totals.global_discount_amount == Money.zero("EUR")
    assert totals.net_ht == Money.zero("EUR")
    assert totals.total_vat == Money.zero("EUR")
    assert totals.total_ttc == Money.zero("EUR")
    assert totals.line_totals == ()


# ---------------------------------------------------------------------------
# compute_document_totals — with global discount
# ---------------------------------------------------------------------------


def test_document_global_percentage_discount_single_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    # lines_ht 100.00; 10% global → 10.00; net 90.00; VAT 90.00×0.20=18.00
    lines = (make_line_item(unit_price=_eur("100"), vat_rate=VatRate.STANDARD),)
    totals = compute_document_totals(
        lines, DiscountSpec(DiscountType.PERCENTAGE, Decimal("10"))
    )
    assert totals.global_discount_amount == _eur("10.00")
    assert totals.net_ht == _eur("90.00")
    assert totals.total_vat == _eur("18.00")
    assert totals.total_ttc == _eur("108.00")


def test_document_global_fixed_discount_single_line(
    make_line_item: Callable[..., LineItem],
) -> None:
    # lines_ht 100.00; fixed 10.00; net 90.00; keep_ratio 0.9; VAT 18.00
    lines = (make_line_item(unit_price=_eur("100"), vat_rate=VatRate.STANDARD),)
    totals = compute_document_totals(
        lines, DiscountSpec(DiscountType.FIXED, Decimal("10"))
    )
    assert totals.global_discount_amount == _eur("10.00")
    assert totals.net_ht == _eur("90.00")
    assert totals.total_vat == _eur("18.00")
    assert totals.total_ttc == _eur("108.00")


def test_document_global_discount_100_percent(
    make_line_item: Callable[..., LineItem],
) -> None:
    lines = (make_line_item(unit_price=_eur("100")),)
    totals = compute_document_totals(
        lines, DiscountSpec(DiscountType.PERCENTAGE, Decimal("100"))
    )
    assert totals.net_ht == Money.zero("EUR")
    assert totals.total_vat == Money.zero("EUR")
    assert totals.total_ttc == Money.zero("EUR")


def test_document_global_discount_two_lines_vat_redistributed(
    make_line_item: Callable[..., LineItem],
) -> None:
    # A: 100.00 @ 20%, B: 200.00 @ 10%; lines_ht 300.00; 10% → 30.00.
    # keep_ratio = 1 - 30/300 = 0.9.
    # VAT_A = (100.00×0.9=90.00) × 0.20 = 18.00
    # VAT_B = (200.00×0.9=180.00) × 0.10 = 18.00 → total_vat 36.00
    lines = (
        make_line_item(unit_price=_eur("100"), vat_rate=VatRate.STANDARD),
        make_line_item(unit_price=_eur("200"), vat_rate=VatRate.INTERMEDIATE),
    )
    totals = compute_document_totals(
        lines, DiscountSpec(DiscountType.PERCENTAGE, Decimal("10"))
    )
    assert totals.global_discount_amount == _eur("30.00")
    assert totals.net_ht == _eur("270.00")
    assert totals.total_vat == _eur("36.00")
    assert totals.total_ttc == _eur("306.00")


def test_document_global_fixed_discount_caps_at_lines_ht(
    make_line_item: Callable[..., LineItem],
) -> None:
    lines = (make_line_item(unit_price=_eur("100")),)
    totals = compute_document_totals(
        lines, DiscountSpec(DiscountType.FIXED, Decimal("500"))
    )
    assert totals.global_discount_amount == _eur("100.00")
    assert totals.net_ht == Money.zero("EUR")
    assert totals.total_vat == Money.zero("EUR")
    assert totals.total_ttc == Money.zero("EUR")


@pytest.mark.parametrize(
    "global_discount",
    [
        None,
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("10")),
        DiscountSpec(DiscountType.PERCENTAGE, Decimal("100")),
        DiscountSpec(DiscountType.FIXED, Decimal("50")),
        DiscountSpec(DiscountType.FIXED, Decimal("1000")),
    ],
)
def test_document_ttc_equals_net_plus_vat(
    make_line_item: Callable[..., LineItem],
    global_discount: DiscountSpec | None,
) -> None:
    lines = (
        make_line_item(unit_price=_eur("100"), vat_rate=VatRate.STANDARD),
        make_line_item(unit_price=_eur("200"), vat_rate=VatRate.INTERMEDIATE),
    )
    totals = compute_document_totals(lines, global_discount)
    assert totals.total_ttc == totals.net_ht + totals.total_vat


# ---------------------------------------------------------------------------
# DocumentTotals — structural checks
# ---------------------------------------------------------------------------


def test_document_line_totals_length(
    make_line_item: Callable[..., LineItem],
) -> None:
    lines = (
        make_line_item(unit_price=_eur("100")),
        make_line_item(unit_price=_eur("200")),
        make_line_item(unit_price=_eur("300")),
    )
    totals = compute_document_totals(lines)
    assert len(totals.line_totals) == 3
    assert all(isinstance(lt, LineTotal) for lt in totals.line_totals)


def test_document_lines_ht_is_sum_of_line_net_ht(
    make_line_item: Callable[..., LineItem],
) -> None:
    lines = (
        make_line_item(unit_price=_eur("100")),
        make_line_item(unit_price=_eur("250")),
    )
    totals = compute_document_totals(lines)
    summed = totals.line_totals[0].net_ht + totals.line_totals[1].net_ht
    assert totals.lines_ht == summed
