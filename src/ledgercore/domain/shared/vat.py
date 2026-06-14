from __future__ import annotations

from decimal import Decimal
from enum import Enum


class VatRate(Enum):
    """Legal VAT rates applicable in France (requirements §2.3).

    Values are Decimal multipliers (e.g. Decimal("0.20") for 20 %).
    Use `rate` to get the multiplier and `is_exempt` to branch on zero-rate
    lines without comparing raw Decimal values at call sites.
    """

    STANDARD = Decimal("0.20")      # 20 % — general rate
    INTERMEDIATE = Decimal("0.10")  # 10 % — restaurants, transport, renovation
    REDUCED = Decimal("0.055")      # 5.5 % — food, books, energy
    ZERO = Decimal("0.00")          # 0 % — exports, intra-EU, article-293B exemption

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def rate(self) -> Decimal:
        """Decimal multiplier ready for arithmetic (e.g. unit_price * vat.rate)."""
        return self.value  # type: ignore[return-value]

    @property
    def is_exempt(self) -> bool:
        """True when no VAT is applied (zero-rate or small-business exemption)."""
        return self.value == Decimal("0.00")

    @property
    def display_name(self) -> str:
        """Human-readable percentage string, e.g. '5.5 %' or '20 %'."""
        pct = self.value * 100
        # normalize() removes trailing zeros; :f avoids scientific notation
        return f"{pct.normalize():f} %"

    # ------------------------------------------------------------------
    # Lookup helpers
    # ------------------------------------------------------------------

    @classmethod
    def from_rate(cls, rate: Decimal) -> VatRate:
        """Return the VatRate matching a given Decimal multiplier.

        Raises ValueError for unknown rates — call sites must use only the
        four legally defined values.
        """
        for member in cls:
            if member.value == rate:
                return member
        raise ValueError(
            f"No VatRate defined for multiplier {rate!r}. "
            f"Allowed values: {[m.value for m in cls]}"
        )
