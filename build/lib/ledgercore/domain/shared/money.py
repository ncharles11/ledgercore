from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Union

# ---------------------------------------------------------------------------
# Centralised rounding policy — single source of truth for the whole domain.
# Numeric(10, 2) in PostgreSQL; ROUND_HALF_UP for invoice compliance.
# ---------------------------------------------------------------------------
_ROUNDING = ROUND_HALF_UP
_PLACES = Decimal("0.01")


def _coerce(value: Union[int, str, Decimal]) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass(frozen=True)
class Money:
    """Immutable monetary value object backed by Decimal.

    Every instance is constructed in canonical form (2 d.p., ROUND_HALF_UP)
    so arithmetic results are always ready to persist as Numeric(10, 2).
    """

    amount: Decimal
    currency: str = "EUR"

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal):
            object.__setattr__(self, "amount", _coerce(self.amount))
        object.__setattr__(
            self, "amount", self.amount.quantize(_PLACES, rounding=_ROUNDING)
        )
        if not self.currency:
            raise ValueError("currency must be a non-empty ISO 4217 code")

    # ------------------------------------------------------------------
    # Arithmetic
    # ------------------------------------------------------------------

    def __add__(self, other: Money) -> Money:
        self._check_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor: Union[Decimal, int, str]) -> Money:
        """Scale by a dimensionless factor (VAT rate, discount ratio, quantity)."""
        return Money(self.amount * _coerce(factor), self.currency)

    def __rmul__(self, factor: Union[Decimal, int, str]) -> Money:
        return self.__mul__(factor)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __abs__(self) -> Money:
        return Money(abs(self.amount), self.currency)

    # ------------------------------------------------------------------
    # Comparison (eq + hash provided by frozen dataclass)
    # ------------------------------------------------------------------

    def __lt__(self, other: Money) -> bool:
        self._check_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._check_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._check_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._check_currency(other)
        return self.amount >= other.amount

    # ------------------------------------------------------------------
    # Internal guard
    # ------------------------------------------------------------------

    def _check_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ValueError(
                f"Currency mismatch: cannot operate on {self.currency} and {other.currency}"
            )

    # ------------------------------------------------------------------
    # Predicates
    # ------------------------------------------------------------------

    @property
    def is_zero(self) -> bool:
        return self.amount == Decimal("0.00")

    @property
    def is_positive(self) -> bool:
        return self.amount > Decimal("0.00")

    @property
    def is_negative(self) -> bool:
        return self.amount < Decimal("0.00")

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    @classmethod
    def of(cls, amount: Union[int, str, Decimal], currency: str = "EUR") -> Money:
        """Primary factory; accepts int, str, or Decimal."""
        return cls(_coerce(amount), currency)

    @classmethod
    def zero(cls, currency: str = "EUR") -> Money:
        return cls(Decimal("0"), currency)

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    def __str__(self) -> str:
        return f"{self.amount} {self.currency}"

    def __repr__(self) -> str:
        return f"Money(amount={self.amount!r}, currency={self.currency!r})"
