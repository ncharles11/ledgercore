from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from ledgercore.domain.documents.entities import Invoice, LineItem
from ledgercore.domain.documents.value_objects import DiscountSpec
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.application.ports.unit_of_work import UnitOfWork


# ---------------------------------------------------------------------------
# Command / Result  (plain dataclasses — no Pydantic; the API layer converts)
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
class CreateInvoiceCommand:
    company_id: uuid.UUID
    client_id: uuid.UUID
    issue_date: datetime.date
    due_date: datetime.date
    lines: tuple[LineItemInput, ...]
    global_discount: DiscountSpec | None = field(default=None)
    notes: str = field(default="")


@dataclass(frozen=True)
class CreateInvoiceResult:
    invoice_id: uuid.UUID
    status: str  # always "draft"


# ---------------------------------------------------------------------------
# Use case
# ---------------------------------------------------------------------------


class CreateInvoice:
    """Create a new invoice in DRAFT status.

    RBAC (Admin / Manager required) is enforced upstream by the FastAPI
    dependency; this use case only applies domain rules.
    """

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self, cmd: CreateInvoiceCommand) -> CreateInvoiceResult:
        # Build immutable domain LineItems from raw input.
        # LineItem.__post_init__ validates quantity > 0, price ≥ 0, non-blank desc.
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

        invoice = Invoice(
            id=uuid.uuid4(),
            company_id=cmd.company_id,
            client_id=cmd.client_id,
            lines=lines,
            issue_date=cmd.issue_date,
            due_date=cmd.due_date,
            global_discount=cmd.global_discount,
            notes=cmd.notes,
        )

        async with self._uow:
            await self._uow.invoices.save(invoice)
            await self._uow.commit()

        return CreateInvoiceResult(
            invoice_id=invoice.id,
            status=invoice.status.value,
        )
