from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from ledgercore.domain.shared.money import Money


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def test_of_accepts_int() -> None:
    assert Money.of(10).amount == Decimal("10.00")


def test_of_accepts_str() -> None:
    assert Money.of("10.5").amount == Decimal("10.50")


def test_of_accepts_decimal() -> None:
    assert Money.of(Decimal("10.5")).amount == Decimal("10.50")


def test_of_default_currency_is_eur() -> None:
    assert Money.of(1).currency == "EUR"


def test_of_explicit_currency() -> None:
    assert Money.of(1, "USD").currency == "USD"


def test_zero_amount_is_zero() -> None:
    assert Money.zero().amount == Decimal("0.00")


def test_zero_default_currency_is_eur() -> None:
    assert Money.zero().currency == "EUR"


def test_zero_explicit_currency() -> None:
    assert Money.zero("GBP").currency == "GBP"


# ---------------------------------------------------------------------------
# Rounding policy: ROUND_HALF_UP at 2 d.p.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.005", "10.01"),  # half rounds up
        ("10.004", "10.00"),  # below half rounds down
        ("10.015", "10.02"),  # half rounds up
        ("10.014", "10.01"),  # below half rounds down
        ("0.005", "0.01"),
        ("-10.005", "-10.01"),  # ROUND_HALF_UP away from zero on .5
    ],
)
def test_rounding_policy_half_up(raw: str, expected: str) -> None:
    assert Money.of(raw).amount == Decimal(expected)


# ---------------------------------------------------------------------------
# Addition / subtraction
# ---------------------------------------------------------------------------


def test_add_same_currency() -> None:
    assert Money.of("1.50") + Money.of("2.25") == Money.of("3.75")


def test_sub_same_currency() -> None:
    assert Money.of("5.00") - Money.of("1.25") == Money.of("3.75")


def test_add_currency_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="Currency mismatch"):
        _ = Money.of(1, "EUR") + Money.of(1, "USD")


def test_sub_currency_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="Currency mismatch"):
        _ = Money.of(1, "EUR") - Money.of(1, "USD")


# ---------------------------------------------------------------------------
# Multiplication (and reflected multiplication)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "factor",
    [3, "3", Decimal("3")],
)
def test_mul_by_int_str_decimal(factor: int | str | Decimal) -> None:
    assert Money.of("10.00") * factor == Money.of("30.00")


def test_mul_applies_rounding_to_result() -> None:
    # 10.00 * 0.205 = 2.05 exactly; use a value that needs rounding.
    # 10.01 * 0.5 = 5.005 -> ROUND_HALF_UP -> 5.01
    assert Money.of("10.01") * Decimal("0.5") == Money.of("5.01")


def test_rmul_matches_mul() -> None:
    assert 3 * Money.of("10.00") == Money.of("10.00") * 3


def test_rmul_with_decimal() -> None:
    assert Decimal("0.20") * Money.of("100.00") == Money.of("20.00")


# ---------------------------------------------------------------------------
# Unary operators
# ---------------------------------------------------------------------------


def test_neg() -> None:
    assert -Money.of("10.00") == Money.of("-10.00")


def test_neg_preserves_currency() -> None:
    assert (-Money.of("10.00", "USD")).currency == "USD"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("-10.00", "10.00"), ("10.00", "10.00"), ("0.00", "0.00")],
)
def test_abs(raw: str, expected: str) -> None:
    assert abs(Money.of(raw)) == Money.of(expected)


# ---------------------------------------------------------------------------
# Comparisons (same currency)
# ---------------------------------------------------------------------------


def test_lt() -> None:
    assert Money.of("1.00") < Money.of("2.00")


def test_le_equal() -> None:
    assert Money.of("2.00") <= Money.of("2.00")


def test_le_less() -> None:
    assert Money.of("1.00") <= Money.of("2.00")


def test_gt() -> None:
    assert Money.of("2.00") > Money.of("1.00")


def test_ge_equal() -> None:
    assert Money.of("2.00") >= Money.of("2.00")


def test_ge_greater() -> None:
    assert Money.of("2.00") >= Money.of("1.00")


def test_eq_same_currency() -> None:
    assert Money.of("2.00") == Money.of("2.00")


def test_eq_different_currency_is_false() -> None:
    # Equality on a frozen dataclass compares all fields, so a currency
    # difference yields False rather than raising.
    assert Money.of("2.00", "EUR") != Money.of("2.00", "USD")


@pytest.mark.parametrize(
    "op",
    [
        lambda a, b: a < b,
        lambda a, b: a <= b,
        lambda a, b: a > b,
        lambda a, b: a >= b,
    ],
)
def test_ordering_currency_mismatch_raises(
    op: Callable[[Money, Money], bool],
) -> None:
    left = Money.of("1.00", "EUR")
    right = Money.of("1.00", "USD")
    with pytest.raises(ValueError, match="Currency mismatch"):
        op(left, right)


# ---------------------------------------------------------------------------
# Predicates
# ---------------------------------------------------------------------------


def test_is_zero_true() -> None:
    assert Money.zero().is_zero is True


def test_is_zero_false() -> None:
    assert Money.of("0.01").is_zero is False


def test_is_positive_true() -> None:
    assert Money.of("0.01").is_positive is True


def test_is_positive_false_for_zero() -> None:
    assert Money.zero().is_positive is False


def test_is_positive_false_for_negative() -> None:
    assert Money.of("-0.01").is_positive is False


def test_is_negative_true() -> None:
    assert Money.of("-0.01").is_negative is True


def test_is_negative_false_for_zero() -> None:
    assert Money.zero().is_negative is False


def test_is_negative_false_for_positive() -> None:
    assert Money.of("0.01").is_negative is False


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------


def test_str() -> None:
    assert str(Money.of("10.5", "USD")) == "10.50 USD"


def test_repr() -> None:
    assert repr(Money.of("10.5", "USD")) == (
        "Money(amount=Decimal('10.50'), currency='USD')"
    )


# ---------------------------------------------------------------------------
# Immutability & invariants
# ---------------------------------------------------------------------------


def test_amount_assignment_raises_frozen() -> None:
    money = Money.of("10.00")
    with pytest.raises(FrozenInstanceError):
        money.amount = Decimal("20.00")  # type: ignore[misc]


def test_currency_assignment_raises_frozen() -> None:
    money = Money.of("10.00")
    with pytest.raises(FrozenInstanceError):
        money.currency = "USD"  # type: ignore[misc]


def test_empty_currency_raises() -> None:
    with pytest.raises(ValueError, match="non-empty ISO 4217 code"):
        Money.of("10.00", "")


def test_is_hashable() -> None:
    # Frozen dataclass provides __hash__; usable as a dict/set key.
    assert {Money.of("1.00"), Money.of("1.00")} == {Money.of("1.00")}
