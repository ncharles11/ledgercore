from __future__ import annotations


class DomainError(Exception):
    """Root of the domain error hierarchy.

    All business-rule violations raise a subclass so that
    ``api/middleware/error_handler.py`` can map each to the correct HTTP
    status in a single dispatch table — use cases never raise HTTP exceptions.
    """


# ---------------------------------------------------------------------------
# Document lifecycle (maps to HTTP 409 Conflict)
# ---------------------------------------------------------------------------


class IllegalTransition(DomainError):
    """FSM: attempted state transition is not permitted from the current state.

    Example: sending an invoice that is already Paid.
    """


class ImmutableDocument(DomainError):
    """A finalised document cannot be mutated (requirements §2.2).

    Corrections must be issued as a CreditNote; this error is raised by the
    state machine whenever a mutating operation targets a Sent/Paid document.
    """


class NumberingConflict(DomainError):
    """Gap-free sequential number could not be allocated (requirements §5.2).

    Raised by the domain numbering policy when the infrastructure adapter
    signals a concurrency conflict on the per-company counter lock.
    """


# ---------------------------------------------------------------------------
# Access control (maps to HTTP 403 Forbidden)
# ---------------------------------------------------------------------------


class PermissionDenied(DomainError):
    """Actor does not hold the required role or permission.

    Raised by ``domain/identity/rbac.py`` after consulting the
    Owner / Manager / Client permission matrix.
    """


# ---------------------------------------------------------------------------
# Input invariants (map to HTTP 422 Unprocessable Entity)
# ---------------------------------------------------------------------------


class InvalidDiscount(DomainError):
    """Discount specification violates domain constraints.

    E.g. a percentage outside [0, 100] or a fixed discount exceeding the
    line-item amount.
    """


class InvalidAmount(DomainError):
    """Monetary amount violates a domain constraint.

    E.g. a negative unit price on a non-credit-note line item, or a zero
    quantity.
    """
