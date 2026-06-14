from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.domain.documents.entities import LineItem
from ledgercore.domain.documents.value_objects import DiscountSpec, DiscountType


# ---------------------------------------------------------------------------
# Result value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineTotal:
    """Full financial breakdown for one LineItem."""

    subtotal_ht: Money      # quantity × unit_price  (before line discount)
    discount_amount: Money  # deducted line discount
    net_ht: Money           # subtotal_ht − discount_amount
    vat_amount: Money       # net_ht × vat_rate
    total_ttc: Money        # net_ht + vat_amount
    vat_rate: VatRate       # retained for global-discount VAT redistribution


@dataclass(frozen=True)
class DocumentTotals:
    """Full financial breakdown for a document (§2.3).

    ``total_ttc`` is the canonical amount due by the client.
    """

    line_totals: tuple[LineTotal, ...]
    lines_ht: Money                # Σ line.net_ht (before global discount)
    global_discount_amount: Money  # global discount deducted from lines_ht
    net_ht: Money                  # lines_ht − global_discount_amount
    total_vat: Money               # VAT on the discount-adjusted per-line amounts
    total_ttc: Money               # net_ht + total_vat


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _sum_money(amounts: Iterable[Money], currency: str) -> Money:
    """Accumulate Money values; Mypy-safe alternative to ``sum(..., start=Money.zero())``."""
    total = Money.zero(currency)
    for amount in amounts:
        total = total + amount
    return total


def _discount_amount(base: Money, spec: DiscountSpec | None) -> Money:
    """Compute the monetary value of a discount applied to ``base``.

    Fixed discounts are capped at ``base`` so the net amount can never go
    below zero (a validation error at entry time is a separate concern).
    """
    if spec is None:
        return Money.zero(base.currency)
    if spec.type is DiscountType.PERCENTAGE:
        return base * (spec.value / Decimal("100"))
    # FIXED: cap at base to guarantee net_ht ≥ 0
    fixed = Money.of(spec.value, base.currency)
    return fixed if fixed <= base else base


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compute_line_total(line: LineItem) -> LineTotal:
    """Compute the financial breakdown for a single LineItem (§2.3)."""
    subtotal_ht = line.unit_price * line.quantity
    discount_amount = _discount_amount(subtotal_ht, line.discount)
    net_ht = subtotal_ht - discount_amount
    vat_amount = net_ht * line.vat_rate.rate
    return LineTotal(
        subtotal_ht=subtotal_ht,
        discount_amount=discount_amount,
        net_ht=net_ht,
        vat_amount=vat_amount,
        total_ttc=net_ht + vat_amount,
        vat_rate=line.vat_rate,
    )


def compute_document_totals(
    lines: tuple[LineItem, ...],
    global_discount: DiscountSpec | None = None,
    currency: str = "EUR",
) -> DocumentTotals:
    """Compute the full financial breakdown for a document (§2.3).

    Algorithm:
    1. Compute per-line totals (each with its own line-level discount).
    2. Sum per-line ``net_ht`` → ``lines_ht``.
    3. Apply global discount to ``lines_ht`` → ``global_discount_amount``.
    4. Distribute the global discount proportionally across VAT-rate buckets:
       each line's adjusted HT = ``line.net_ht × keep_ratio``, then VAT is
       computed on that adjusted amount.  This ensures VAT is always
       calculated on the correct taxable base after all discounts.
    5. ``total_ttc = net_ht + total_vat``.
    """
    line_totals = tuple(compute_line_total(line) for line in lines)

    lines_ht = _sum_money((lt.net_ht for lt in line_totals), currency)
    global_discount_amount = _discount_amount(lines_ht, global_discount)
    net_ht = lines_ht - global_discount_amount

    if global_discount_amount.is_zero or lines_ht.is_zero:
        # No redistribution needed: use the pre-computed per-line VAT amounts.
        total_vat = _sum_money((lt.vat_amount for lt in line_totals), currency)
    else:
        # Proportional factor remaining after the global discount.
        keep_ratio = Decimal("1") - (
            global_discount_amount.amount / lines_ht.amount
        )
        total_vat = _sum_money(
            (lt.net_ht * keep_ratio * lt.vat_rate.rate for lt in line_totals),
            currency,
        )

    return DocumentTotals(
        line_totals=line_totals,
        lines_ht=lines_ht,
        global_discount_amount=global_discount_amount,
        net_ht=net_ht,
        total_vat=total_vat,
        total_ttc=net_ht + total_vat,
    )
