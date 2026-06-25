from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from ledgercore.domain.shared.errors import InvalidAmount
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)


@dataclass(frozen=True)
class LineItem:
    """One line on a commercial document.

    Frozen so that document entities embedding it in a ``tuple`` are fully
    immutable at the Python level; the FSM in ``state_machine.py`` enforces
    the business rules for when structural edits are still permitted.
    """

    id: uuid.UUID
    description: str
    quantity: Decimal       # strictly positive
    unit_price: Money       # non-negative; currency establishes the document currency
    vat_rate: VatRate
    discount: DiscountSpec | None = field(default=None)

    def __post_init__(self) -> None:
        if self.quantity <= Decimal("0"):
            raise InvalidAmount("LineItem quantity must be strictly positive")
        if self.unit_price.is_negative:
            raise InvalidAmount("LineItem unit_price cannot be negative")
        if not self.description.strip():
            raise ValueError("LineItem description cannot be blank")


@dataclass(frozen=True)
class Invoice:
    """Invoice document — structurally immutable once it leaves DRAFT (§2.2, §5.3).

    Use ``state_machine.transition_invoice`` to advance the status and receive
    a new ``Invoice`` instance; never mutate fields directly.
    """

    id: uuid.UUID
    company_id: uuid.UUID
    client_id: uuid.UUID
    lines: tuple[LineItem, ...]
    issue_date: datetime.date
    due_date: datetime.date
    status: InvoiceStatus = field(default=InvoiceStatus.DRAFT)
    number: DocumentNumber | None = field(default=None)
    global_discount: DiscountSpec | None = field(default=None)
    notes: str = field(default="")

    @property
    def is_frozen(self) -> bool:
        """True once any non-DRAFT status is reached; all edits raise ImmutableDocument."""
        return self.status is not InvoiceStatus.DRAFT

    @property
    def currency(self) -> str:
        """Document currency derived from the first line (all lines share one currency)."""
        return self.lines[0].unit_price.currency if self.lines else "EUR"


@dataclass(frozen=True)
class Quote:
    """Quote document — structurally immutable once it leaves DRAFT."""

    id: uuid.UUID
    company_id: uuid.UUID
    client_id: uuid.UUID
    lines: tuple[LineItem, ...]
    issue_date: datetime.date
    valid_until: datetime.date
    status: QuoteStatus = field(default=QuoteStatus.DRAFT)
    number: DocumentNumber | None = field(default=None)
    global_discount: DiscountSpec | None = field(default=None)
    notes: str = field(default="")

    @property
    def is_frozen(self) -> bool:
        return self.status is not QuoteStatus.DRAFT

    @property
    def currency(self) -> str:
        return self.lines[0].unit_price.currency if self.lines else "EUR"


@dataclass(frozen=True)
class CreditNote:
    """Credit note correcting a finalised invoice (requirements §2.2).

    Linked to the original invoice via ``original_invoice_id``.  A CreditNote
    has no draft/sent lifecycle — it is always immediately issued.
    Lines carry the same amounts as the corrected invoice lines (positive);
    the reversal semantics come from the document type, not negative amounts.
    """

    id: uuid.UUID
    company_id: uuid.UUID
    client_id: uuid.UUID
    original_invoice_id: uuid.UUID
    lines: tuple[LineItem, ...]
    issue_date: datetime.date
    number: DocumentNumber | None = field(default=None)
    notes: str = field(default="")

    @property
    def currency(self) -> str:
        return self.lines[0].unit_price.currency if self.lines else "EUR"
