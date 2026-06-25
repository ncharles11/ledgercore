from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from ledgercore.domain.shared.errors import InvalidDiscount


class InvoiceStatus(Enum):
    """Life-cycle states for an Invoice (requirements §2.2)."""

    DRAFT = "draft"
    SENT = "sent"
    PAID = "paid"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"  # terminal state after a CreditNote is issued


class QuoteStatus(Enum):
    """Life-cycle states for a Quote (requirements §2.2)."""

    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"


class DiscountType(Enum):
    PERCENTAGE = "percentage"  # value ∈ [0, 100]
    FIXED = "fixed"            # absolute amount in the document's currency


@dataclass(frozen=True)
class DiscountSpec:
    """Discount applied to a single line item or to the whole document (§2.3).

    ``value`` is a plain ``Decimal``:
    - ``PERCENTAGE``: a number in [0, 100] (e.g. ``Decimal("10")`` for 10 %)
    - ``FIXED``: a non-negative monetary amount in the document's currency
    """

    type: DiscountType
    value: Decimal

    def __post_init__(self) -> None:
        if self.type is DiscountType.PERCENTAGE:
            if not (Decimal("0") <= self.value <= Decimal("100")):
                raise InvalidDiscount(
                    f"Percentage discount must be in [0, 100], got {self.value!r}"
                )
        else:
            if self.value < Decimal("0"):
                raise InvalidDiscount(
                    f"Fixed discount must be non-negative, got {self.value!r}"
                )


@dataclass(frozen=True)
class DocumentNumber:
    """Gap-free sequential document number (requirements §5.2).

    Default scheme (open question §10 Q1): per-company, per-year reset.
    Format: ``{prefix}-{year}-{sequence:04d}`` → e.g. ``INV-2026-0001``.

    The number is assigned by the infrastructure adapter (PG locked counter)
    and injected into the domain via ``state_machine.transition_invoice``.
    """

    prefix: str    # "INV" or "QTE"
    year: int
    sequence: int  # 1-based, gap-free within (company, year)

    def __str__(self) -> str:
        return f"{self.prefix}-{self.year}-{self.sequence:04d}"

    def __repr__(self) -> str:
        return f"DocumentNumber({str(self)!r})"
