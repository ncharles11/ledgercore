from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from ledgercore.domain.documents.entities import LineItem, Quote
from ledgercore.domain.documents.value_objects import DiscountSpec
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.application.ports.unit_of_work import UnitOfWork


# ---------------------------------------------------------------------------
# Command / Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineItemInput:
    """Raw line data supplied by the caller; validated by the domain on construction."""

    description: str
    quantity: Decimal
    unit_price: Decimal          # monetary amount in ``currency``
    vat_rate: VatRate
    currency: str = field(default="EUR")
    discount: DiscountSpec | None = field(default=None)


@dataclass(frozen=True)
class CreateQuoteCommand:
    company_id: uuid.UUID
    client_id: uuid.UUID
    issue_date: datetime.date
    valid_until: datetime.date   # quote expiry date (no ``due_date`` on quotes)
    lines: tuple[LineItemInput, ...]
    global_discount: DiscountSpec | None = field(default=None)
    notes: str = field(default="")


@dataclass(frozen=True)
class CreateQuoteResult:
    quote_id: uuid.UUID
    status: str  # always "draft"


# ---------------------------------------------------------------------------
# Use case
# ---------------------------------------------------------------------------


class CreateQuote:
    """Create a new quote in DRAFT status.

    RBAC (Admin / Manager required) is enforced upstream by the FastAPI
    dependency; this use case only applies domain rules.
    """

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self, cmd: CreateQuoteCommand) -> CreateQuoteResult:
        lines: tuple[LineItem, ...] = tuple(
            LineItem(
                id=uuid.uuid4(),
                description=li.description,
                quantity=li.quantity,
                unit_price=Money.of(li.unit_price, li.currency),
                vat_rate=li.vat_rate,
                discount=li.discount,
            )
            for li in cmd.lines
        )

        quote = Quote(
            id=uuid.uuid4(),
            company_id=cmd.company_id,
            client_id=cmd.client_id,
            lines=lines,
            issue_date=cmd.issue_date,
            valid_until=cmd.valid_until,
            global_discount=cmd.global_discount,
            notes=cmd.notes,
        )

        async with self._uow:
            await self._uow.quotes.save(quote)
            await self._uow.commit()

        return CreateQuoteResult(
            quote_id=quote.id,
            status=quote.status.value,
        )
