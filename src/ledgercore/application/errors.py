from __future__ import annotations

import uuid


class ApplicationError(Exception):
    """Root for application-layer errors that are distinct from domain invariants.

    Domain invariants (illegal FSM transition, immutable document, etc.) raise
    ``DomainError`` subclasses.  Application errors represent situations like
    "entity not found" that the router maps to HTTP 404 / 409 responses via the
    global error handler — use cases never raise HTTP exceptions directly.
    """


class InvoiceNotFound(ApplicationError):
    def __init__(self, invoice_id: uuid.UUID) -> None:
        super().__init__(f"Invoice {invoice_id} not found")
        self.invoice_id = invoice_id


class QuoteNotFound(ApplicationError):
    def __init__(self, quote_id: uuid.UUID) -> None:
        super().__init__(f"Quote {quote_id} not found")
        self.quote_id = quote_id


class QuoteNotConvertible(ApplicationError):
    """Raised when a quote is not in ACCEPTED status at conversion time."""

    def __init__(self, quote_id: uuid.UUID, current_status: str) -> None:
        super().__init__(
            f"Quote {quote_id} cannot be converted to an invoice "
            f"(current status: {current_status!r}; must be 'accepted')"
        )
        self.quote_id = quote_id
        self.current_status = current_status
