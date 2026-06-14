"""Tests for the ``ValidateInvoice`` use case — covering every path in ``execute``."""

from __future__ import annotations

import dataclasses
import datetime
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest

from ledgercore.application.errors import InvoiceNotFound
from ledgercore.application.invoices.create_invoice import (
    CreateInvoice,
    CreateInvoiceCommand,
    CreateInvoiceResult,
    LineItemInput,
)
from ledgercore.application.invoices.validate_invoice import (
    ValidateInvoice,
    ValidateInvoiceCommand,
)
from ledgercore.domain.documents.value_objects import DocumentNumber, InvoiceStatus
from ledgercore.domain.shared.errors import ImmutableDocument, PermissionDenied
from ledgercore.domain.shared.vat import VatRate

from tests.unit.application.fakes import (
    CommitOrderRecordingUoW,
    FailingOnCommitUoW,
    FakeClock,
    FakeNumberAllocator,
    FakeTaskDispatcher,
    FakeUoW,
)

# A foreign company used to exercise the multi-tenancy guard.
_OTHER_COMPANY_ID = uuid.UUID("00000000-0000-0000-0000-0000000000ff")
_ISSUE_DATE = datetime.date(2026, 6, 14)
_DUE_DATE = datetime.date(2026, 7, 14)


def _draft_command(
    company_id: uuid.UUID, client_id: uuid.UUID
) -> CreateInvoiceCommand:
    return CreateInvoiceCommand(
        company_id=company_id,
        client_id=client_id,
        issue_date=_ISSUE_DATE,
        due_date=_DUE_DATE,
        lines=(
            LineItemInput(
                description="Consulting",
                quantity=Decimal("1"),
                unit_price=Decimal("100.00"),
                vat_rate=VatRate.STANDARD,
            ),
        ),
    )


async def test_happy_path_returns_sent_with_number_and_commits(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    # Reset the commit flag set during draft creation so we assert on validation.
    uow.committed = False
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    result = await validate_invoice_uc.execute(cmd)

    assert result.status == "sent"
    assert result.number == "INV-2026-0001"
    assert uow.committed is True


async def test_number_is_assigned_on_persisted_invoice(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    await validate_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(draft.invoice_id)
    assert stored is not None
    assert stored.number == DocumentNumber("INV", 2026, 1)


async def test_status_transitions_to_sent_on_persisted_invoice(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    await validate_invoice_uc.execute(cmd)

    stored = await uow.invoices.get(draft.invoice_id)
    assert stored is not None
    assert stored.status is InvoiceStatus.SENT


async def test_pdf_task_is_dispatched(
    validate_invoice_uc: ValidateInvoice,
    task_dispatcher: FakeTaskDispatcher,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    await validate_invoice_uc.execute(cmd)

    assert ("pdf", draft.invoice_id) in task_dispatcher.calls


async def test_webhook_task_is_dispatched(
    validate_invoice_uc: ValidateInvoice,
    task_dispatcher: FakeTaskDispatcher,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    await validate_invoice_uc.execute(cmd)

    assert ("webhook", "invoice.validated") in task_dispatcher.calls


async def test_tasks_are_dispatched_after_commit(
    number_allocator: FakeNumberAllocator,
    clock: FakeClock,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    """Prove ordering: the validation commit is recorded before any dispatch."""
    sequence: list[str] = []
    order_uow = CommitOrderRecordingUoW(sequence)

    class OrderingDispatcher(FakeTaskDispatcher):
        """Appends to the shared sequence on each dispatch to capture order."""

        async def dispatch_generate_pdf(self, invoice_id: uuid.UUID) -> None:
            sequence.append("dispatch_pdf")
            await super().dispatch_generate_pdf(invoice_id)

        async def dispatch_deliver_webhook(
            self, event_type: str, payload_json: str
        ) -> None:
            sequence.append("dispatch_webhook")
            await super().dispatch_deliver_webhook(event_type, payload_json)

    dispatcher = OrderingDispatcher()

    draft = await CreateInvoice(order_uow).execute(
        _draft_command(company_id, client_id)
    )

    validate_uc = ValidateInvoice(order_uow, number_allocator, dispatcher, clock)
    await validate_uc.execute(
        ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)
    )

    last_commit_index = max(i for i, tag in enumerate(sequence) if tag == "commit")
    dispatch_indices = [
        i
        for i, tag in enumerate(sequence)
        if tag in {"dispatch_pdf", "dispatch_webhook"}
    ]
    assert dispatch_indices, "expected at least one dispatch call"
    assert all(i > last_commit_index for i in dispatch_indices)


async def test_no_dispatch_when_commit_fails(
    number_allocator: FakeNumberAllocator,
    clock: FakeClock,
    task_dispatcher: FakeTaskDispatcher,
    company_id: uuid.UUID,
    client_id: uuid.UUID,
) -> None:
    """If the validation commit raises, no post-commit side effects fire."""
    failing_uow = FailingOnCommitUoW()
    # Seed a DRAFT invoice directly into the failing UoW's store so ``get`` hits.
    seed_uow = FakeUoW()
    draft = await CreateInvoice(seed_uow).execute(
        _draft_command(company_id, client_id)
    )
    stored = await seed_uow.invoices.get(draft.invoice_id)
    assert stored is not None
    await failing_uow.invoices.save(stored)

    validate_uc = ValidateInvoice(
        failing_uow, number_allocator, task_dispatcher, clock
    )
    cmd = ValidateInvoiceCommand(invoice_id=stored.id, company_id=company_id)

    with pytest.raises(FailingOnCommitUoW.CommitError, match="commit failed"):
        await validate_uc.execute(cmd)

    assert task_dispatcher.calls == []
    assert failing_uow.rolled_back is True


async def test_invoice_not_found_raises_and_no_commit(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
) -> None:
    missing_id = uuid.UUID("00000000-0000-0000-0000-0000000aaaaa")
    cmd = ValidateInvoiceCommand(invoice_id=missing_id, company_id=company_id)

    with pytest.raises(InvoiceNotFound, match=str(missing_id)):
        await validate_invoice_uc.execute(cmd)

    assert uow.committed is False
    assert uow.rolled_back is True


async def test_wrong_company_raises_permission_denied_and_no_commit(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    uow.committed = False
    cmd = ValidateInvoiceCommand(
        invoice_id=draft.invoice_id, company_id=_OTHER_COMPANY_ID
    )

    with pytest.raises(PermissionDenied, match="does not belong to company"):
        await validate_invoice_uc.execute(cmd)

    assert uow.committed is False
    assert uow.rolled_back is True


@pytest.mark.parametrize(
    "frozen_status",
    [InvoiceStatus.SENT, InvoiceStatus.PAID],
)
async def test_non_draft_invoice_raises_immutable_and_no_commit(
    validate_invoice_uc: ValidateInvoice,
    uow: FakeUoW,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
    frozen_status: InvoiceStatus,
) -> None:
    draft = await make_draft_invoice()
    stored = await uow.invoices.get(draft.invoice_id)
    assert stored is not None
    # Force the persisted invoice into a frozen (non-DRAFT) status directly.
    await uow.invoices.save(dataclasses.replace(stored, status=frozen_status))
    uow.committed = False
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    with pytest.raises(ImmutableDocument, match="immutable"):
        await validate_invoice_uc.execute(cmd)

    assert uow.committed is False
    assert uow.rolled_back is True


async def test_sequential_numbering_across_two_invoices(
    validate_invoice_uc: ValidateInvoice,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft_one = await make_draft_invoice()
    draft_two = await make_draft_invoice()

    result_one = await validate_invoice_uc.execute(
        ValidateInvoiceCommand(
            invoice_id=draft_one.invoice_id, company_id=company_id
        )
    )
    result_two = await validate_invoice_uc.execute(
        ValidateInvoiceCommand(
            invoice_id=draft_two.invoice_id, company_id=company_id
        )
    )

    assert result_one.number == "INV-2026-0001"
    assert result_two.number == "INV-2026-0002"


async def test_allocator_receives_year_from_clock(
    validate_invoice_uc: ValidateInvoice,
    number_allocator: FakeNumberAllocator,
    company_id: uuid.UUID,
    make_draft_invoice: Callable[..., Awaitable[CreateInvoiceResult]],
) -> None:
    draft = await make_draft_invoice()
    cmd = ValidateInvoiceCommand(invoice_id=draft.invoice_id, company_id=company_id)

    await validate_invoice_uc.execute(cmd)

    assert number_allocator.calls == [("INV", company_id, 2026)]
