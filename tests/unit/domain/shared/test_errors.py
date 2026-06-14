from __future__ import annotations

import pytest

from ledgercore.domain.shared.errors import (
    DomainError,
    IllegalTransition,
    ImmutableDocument,
    InvalidAmount,
    InvalidDiscount,
    NumberingConflict,
    PermissionDenied,
)

_CONCRETE_ERRORS: tuple[type[DomainError], ...] = (
    IllegalTransition,
    ImmutableDocument,
    NumberingConflict,
    PermissionDenied,
    InvalidDiscount,
    InvalidAmount,
)


def test_domain_error_is_exception_subclass() -> None:
    assert issubclass(DomainError, Exception)


@pytest.mark.parametrize("error_cls", _CONCRETE_ERRORS)
def test_concrete_error_is_domain_error_subclass(
    error_cls: type[DomainError],
) -> None:
    assert issubclass(error_cls, DomainError)


@pytest.mark.parametrize("error_cls", _CONCRETE_ERRORS)
def test_error_caught_as_its_own_type(
    error_cls: type[DomainError],
) -> None:
    with pytest.raises(error_cls):
        raise error_cls("boom")


@pytest.mark.parametrize("error_cls", _CONCRETE_ERRORS)
def test_error_caught_polymorphically_as_domain_error(
    error_cls: type[DomainError],
) -> None:
    with pytest.raises(DomainError):
        raise error_cls("boom")


@pytest.mark.parametrize("error_cls", _CONCRETE_ERRORS)
def test_error_caught_as_base_exception(
    error_cls: type[DomainError],
) -> None:
    with pytest.raises(Exception):  # noqa: B017, PT011
        raise error_cls("boom")


@pytest.mark.parametrize("error_cls", _CONCRETE_ERRORS)
def test_error_carries_message(error_cls: type[DomainError]) -> None:
    message = f"violation in {error_cls.__name__}"
    error = error_cls(message)
    assert str(error) == message
    assert error.args == (message,)
