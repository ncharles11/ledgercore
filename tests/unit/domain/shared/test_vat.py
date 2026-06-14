from __future__ import annotations

from decimal import Decimal

import pytest

from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------


def test_all_four_members_exist() -> None:
    assert {member.name for member in VatRate} == {
        "STANDARD",
        "INTERMEDIATE",
        "REDUCED",
        "ZERO",
    }


# ---------------------------------------------------------------------------
# .rate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        (VatRate.STANDARD, Decimal("0.20")),
        (VatRate.INTERMEDIATE, Decimal("0.10")),
        (VatRate.REDUCED, Decimal("0.055")),
        (VatRate.ZERO, Decimal("0.00")),
    ],
)
def test_rate_returns_correct_multiplier(
    member: VatRate, expected: Decimal
) -> None:
    assert member.rate == expected


# ---------------------------------------------------------------------------
# .is_exempt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "member",
    [VatRate.STANDARD, VatRate.INTERMEDIATE, VatRate.REDUCED],
)
def test_is_exempt_false_for_nonzero(member: VatRate) -> None:
    assert member.is_exempt is False


def test_is_exempt_true_for_zero() -> None:
    assert VatRate.ZERO.is_exempt is True


# ---------------------------------------------------------------------------
# .display_name
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        (VatRate.STANDARD, "20 %"),
        (VatRate.INTERMEDIATE, "10 %"),
        (VatRate.REDUCED, "5.5 %"),
        (VatRate.ZERO, "0 %"),
    ],
)
def test_display_name(member: VatRate, expected: str) -> None:
    assert member.display_name == expected


# ---------------------------------------------------------------------------
# from_rate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rate", "expected"),
    [
        (Decimal("0.20"), VatRate.STANDARD),
        (Decimal("0.10"), VatRate.INTERMEDIATE),
        (Decimal("0.055"), VatRate.REDUCED),
        (Decimal("0.00"), VatRate.ZERO),
    ],
)
def test_from_rate_known(rate: Decimal, expected: VatRate) -> None:
    assert VatRate.from_rate(rate) is expected


def test_from_rate_unknown_raises() -> None:
    with pytest.raises(ValueError, match="No VatRate defined"):
        VatRate.from_rate(Decimal("0.15"))


# ---------------------------------------------------------------------------
# Integration with Money
# ---------------------------------------------------------------------------


def test_standard_vat_on_round_amount() -> None:
    assert Money.of("100") * VatRate.STANDARD.rate == Money.of("20.00")


def test_reduced_vat_on_round_amount() -> None:
    assert Money.of("100") * VatRate.REDUCED.rate == Money.of("5.50")


def test_zero_vat_yields_zero() -> None:
    assert (Money.of("100") * VatRate.ZERO.rate).is_zero is True


def test_vat_on_non_round_amount_applies_rounding() -> None:
    # base = 100/3 = 33.333... -> Money quantizes to 33.33
    base = Money.of(Decimal("100") / Decimal("3"))
    assert base == Money.of("33.33")
    # 33.33 * 0.20 = 6.666 -> ROUND_HALF_UP at 2 d.p. -> 6.67
    assert base * VatRate.STANDARD.rate == Money.of("6.67")


def test_intermediate_vat_rounding() -> None:
    # 33.33 * 0.10 = 3.333 -> 3.33
    base = Money.of("33.33")
    assert base * VatRate.INTERMEDIATE.rate == Money.of("3.33")
