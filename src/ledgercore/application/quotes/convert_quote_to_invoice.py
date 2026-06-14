from __future__ import annotations

import dataclasses
import datetime
import uuid
from dataclasses import dataclass, field

from ledgercore.domain.documents.entities import Invoice
from ledgercore.domain.documents.value_objects import QuoteStatus
from ledgercore.domain.shared.errors import PermissionDenied
from ledgercore.application.errors import QuoteNotConvertible, QuoteNotFound
from ledgercore.application.ports.clock import Clock
from ledgercore.application.ports.unit_of_work import UnitOfWork


# ---------------------------------------------------------------------------
# Command / Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConvertQuoteToInvoiceCommand:
    quote_id: uuid.UUID
    company_id: uuid.UUID  # actor's company — multi-tenancy scoping
    due_date: datetime.date  # when the resulting invoice payment is due


@dataclass(frozen=True)
class ConvertQuoteToInvoiceResult:
    invoice_id: uuid.UUID
    status: str  # always "draft" — caller must validate_invoice to send it


# ---------------------------------------------------------------------------
# Use case
# ---------------------------------------------------------------------------


class ConvertQuoteToInvoice:
    """Convert an ACCEPTED quote into a DRAFT invoice (requirements §2.2).

    Design decisions (architecture §10 Q2):

    * **Snapshot copy** — line items are cloned with fresh UUIDs so that the
      invoice's lines are an independent record; edits to either document do not
      affect the other.
    * The resulting invoice starts as DRAFT; call ``ValidateInvoice`` to assign
      a sequential number, freeze it, and send it.
    * The originating quote is NOT mutated here — its status remains ACCEPTED.
    """

    def __init__(self, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def execute(
        self, cmd: ConvertQuoteToInvoiceCommand
    ) -> ConvertQuoteToInvoiceResult:
        async with self._uow:
            quote = await self._uow.quotes.get(cmd.quote_id)
            if quote is None:
                raise QuoteNotFound(cmd.quote_id)

            if quote.company_id != cmd.company_id:
                raise PermissionDenied(
                    f"Quote {cmd.quote_id} does not belong to "
                    f"company {cmd.company_id}."
                )

            if quote.status is not QuoteStatus.ACCEPTED:
                raise QuoteNotConvertible(cmd.quote_id, quote.status.value)

            # Snapshot: clone each LineItem with a fresh UUID so the DB stores
            # the invoice's lines independently of the quote's lines.
            snapshot_lines = tuple(
                dataclasses.replace(line, id=uuid.uuid4())
                for line in quote.lines
            )

            invoice = Invoice(
                id=uuid.uuid4(),
                company_id=quote.company_id,
                client_id=quote.client_id,
                lines=snapshot_lines,
                issue_date=self._clock.today(),
                due_date=cmd.due_date,
                global_discount=quote.global_discount,
                notes=quote.notes,
            )

            await self._uow.invoices.save(invoice)
            await self._uow.commit()

        return ConvertQuoteToInvoiceResult(
            invoice_id=invoice.id,
            status=invoice.status.value,
        )
