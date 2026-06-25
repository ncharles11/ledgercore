from __future__ import annotations

import dataclasses

from ledgercore.domain.shared.errors import IllegalTransition, ImmutableDocument
from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.domain.documents.value_objects import (
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)

# ---------------------------------------------------------------------------
# Allowed transitions (requirements §2.2)
#
# Invoice:  Draft ─► Sent ─► Paid
#                         ─► Overdue ─► Paid
#                                    ─► Cancelled
#                         ─► Cancelled
# Quote:    Draft ─► Sent ─► Accepted
#                         ─► Rejected
#                         ─► Expired
# ---------------------------------------------------------------------------

_INVOICE_TRANSITIONS: dict[InvoiceStatus, frozenset[InvoiceStatus]] = {
    InvoiceStatus.DRAFT: frozenset({InvoiceStatus.SENT}),
    InvoiceStatus.SENT: frozenset({
        InvoiceStatus.PAID,
        InvoiceStatus.OVERDUE,
        InvoiceStatus.CANCELLED,
    }),
    InvoiceStatus.PAID: frozenset(),
    InvoiceStatus.OVERDUE: frozenset({InvoiceStatus.PAID, InvoiceStatus.CANCELLED}),
    InvoiceStatus.CANCELLED: frozenset(),
}

_QUOTE_TRANSITIONS: dict[QuoteStatus, frozenset[QuoteStatus]] = {
    QuoteStatus.DRAFT: frozenset({QuoteStatus.SENT}),
    QuoteStatus.SENT: frozenset({
        QuoteStatus.ACCEPTED,
        QuoteStatus.REJECTED,
        QuoteStatus.EXPIRED,
    }),
    QuoteStatus.ACCEPTED: frozenset(),
    QuoteStatus.REJECTED: frozenset(),
    QuoteStatus.EXPIRED: frozenset(),
}


# ---------------------------------------------------------------------------
# Guard helpers — callable directly by use cases for pre-condition checks
# ---------------------------------------------------------------------------


def assert_invoice_editable(invoice: Invoice) -> None:
    """Raise ``ImmutableDocument`` if the invoice cannot be structurally edited.

    Only DRAFT invoices may have their lines, discount, or metadata changed.
    Any non-DRAFT status means the invoice has been sent and is legally frozen;
    corrections must be issued as a ``CreditNote`` (requirements §2.2).
    """
    if invoice.is_frozen:
        raise ImmutableDocument(
            f"Invoice {invoice.id} is in status '{invoice.status.value}' and is "
            "immutable. Issue a CreditNote to correct errors (§2.2)."
        )


def assert_quote_editable(quote: Quote) -> None:
    """Raise ``ImmutableDocument`` if the quote cannot be structurally edited."""
    if quote.is_frozen:
        raise ImmutableDocument(
            f"Quote {quote.id} is in status '{quote.status.value}' and is immutable."
        )


# ---------------------------------------------------------------------------
# Transition functions — always return a *new* instance (functional style)
# ---------------------------------------------------------------------------


def transition_invoice(
    invoice: Invoice,
    to: InvoiceStatus,
    *,
    number: DocumentNumber | None = None,
) -> Invoice:
    """Return a new ``Invoice`` with status advanced to ``to``.

    The ``number`` keyword argument is **required** when ``to`` is
    ``InvoiceStatus.SENT``; it must be supplied by the application use case
    after the infrastructure adapter allocates the next gap-free sequential
    number (requirements §5.2).

    Raises:
        IllegalTransition: if ``to`` is not reachable from the current status.
        IllegalTransition: if transitioning to SENT without a ``DocumentNumber``.
    """
    allowed = _INVOICE_TRANSITIONS.get(invoice.status, frozenset())
    if to not in allowed:
        permitted = sorted(s.value for s in allowed)
        raise IllegalTransition(
            f"Invoice transition '{invoice.status.value}' → '{to.value}' is not "
            f"allowed. Permitted target(s): {permitted or ['(none — terminal state).']}",
        )

    new_number = invoice.number
    if to is InvoiceStatus.SENT:
        if number is None:
            raise IllegalTransition(
                "A DocumentNumber must be provided when transitioning an Invoice to SENT."
            )
        new_number = number

    return dataclasses.replace(invoice, status=to, number=new_number)


def transition_quote(quote: Quote, to: QuoteStatus) -> Quote:
    """Return a new ``Quote`` with status advanced to ``to``.

    Raises:
        IllegalTransition: if ``to`` is not reachable from the current status.
    """
    allowed = _QUOTE_TRANSITIONS.get(quote.status, frozenset())
    if to not in allowed:
        permitted = sorted(s.value for s in allowed)
        raise IllegalTransition(
            f"Quote transition '{quote.status.value}' → '{to.value}' is not "
            f"allowed. Permitted target(s): {permitted or ['(none — terminal state).']}",
        )
    return dataclasses.replace(quote, status=to)
