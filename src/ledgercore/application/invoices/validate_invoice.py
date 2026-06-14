from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

from ledgercore.domain.documents.state_machine import (
    assert_invoice_editable,
    transition_invoice,
)
from ledgercore.domain.documents.value_objects import InvoiceStatus
from ledgercore.domain.shared.errors import PermissionDenied
from ledgercore.application.errors import InvoiceNotFound
from ledgercore.application.ports.clock import Clock
from ledgercore.application.ports.number_allocator import NumberAllocator
from ledgercore.application.ports.task_dispatcher import TaskDispatcher
from ledgercore.application.ports.unit_of_work import UnitOfWork


# ---------------------------------------------------------------------------
# Command / Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ValidateInvoiceCommand:
    invoice_id: uuid.UUID
    company_id: uuid.UUID  # actor's company — used for multi-tenancy scoping


@dataclass(frozen=True)
class ValidateInvoiceResult:
    invoice_id: uuid.UUID
    number: str   # formatted document number, e.g. "INV-2026-0001"
    status: str   # always "sent"


# ---------------------------------------------------------------------------
# Use case
# ---------------------------------------------------------------------------


class ValidateInvoice:
    """Validate (finalise and send) a DRAFT invoice.

    Critical path (architecture §4.1 + requirements §4, §5.2):

    1. Load invoice within the transaction.
    2. Verify multi-tenancy scoping (company_id must match).
    3. Assert DRAFT status via the domain FSM guard.
    4. Allocate the next gap-free sequential number under a DB lock.
    5. Transition DRAFT → SENT (domain FSM, returns a new frozen Invoice).
    6. Persist the updated invoice and commit — atomically with the lock.
    7. Enqueue PDF generation AFTER the commit so the worker always sees a
       committed invoice and no "email sent for uncommitted invoice" is possible.
    """

    def __init__(
        self,
        uow: UnitOfWork,
        number_allocator: NumberAllocator,
        task_dispatcher: TaskDispatcher,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._number_allocator = number_allocator
        self._task_dispatcher = task_dispatcher
        self._clock = clock

    async def execute(self, cmd: ValidateInvoiceCommand) -> ValidateInvoiceResult:
        async with self._uow:
            invoice = await self._uow.invoices.get(cmd.invoice_id)
            if invoice is None:
                raise InvoiceNotFound(cmd.invoice_id)

            # Multi-tenancy guard: the invoice must belong to the actor's company.
            if invoice.company_id != cmd.company_id:
                raise PermissionDenied(
                    f"Invoice {cmd.invoice_id} does not belong to "
                    f"company {cmd.company_id}."
                )

            # Domain guard: only DRAFT invoices can be validated.
            assert_invoice_editable(invoice)

            # Allocate the gap-free number inside the transaction so that the
            # DB lock is released only when the commit succeeds.
            number = await self._number_allocator.allocate_invoice_number(
                company_id=cmd.company_id,
                year=self._clock.today().year,
            )

            # FSM: DRAFT → SENT; injects the allocated number onto the entity.
            sent_invoice = transition_invoice(
                invoice, InvoiceStatus.SENT, number=number
            )

            await self._uow.invoices.save(sent_invoice)
            await self._uow.commit()

        # Post-commit side effects — enqueued AFTER the transaction so retries
        # always operate on a fully persisted, committed invoice.
        assert sent_invoice.number is not None  # guaranteed by transition_invoice
        doc_number = str(sent_invoice.number)

        await self._task_dispatcher.dispatch_generate_pdf(sent_invoice.id)

        payload = json.dumps(
            {
                "event": "invoice.validated",
                "invoice_id": str(sent_invoice.id),
                "number": doc_number,
                "company_id": str(cmd.company_id),
            }
        )
        await self._task_dispatcher.dispatch_deliver_webhook(
            event_type="invoice.validated",
            payload_json=payload,
        )

        return ValidateInvoiceResult(
            invoice_id=sent_invoice.id,
            number=doc_number,
            status=sent_invoice.status.value,
        )
