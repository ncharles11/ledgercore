"""In-memory fake adapters for the four application-layer use cases.

These are plain, fully-typed concrete implementations of the port ABCs — NOT
pytest fixtures. ``conftest.py`` instantiates and wires them. Keeping them as
classes (rather than fixtures) means they are reusable across every test module
and can be subclassed for special scenarios (e.g. a UoW that fails on commit).

No ``unittest.mock`` is used anywhere: the hand-written fakes give full type
safety and let assertions inspect recorded calls directly.
"""

from __future__ import annotations

import datetime
import uuid
from collections import defaultdict
from types import TracebackType
from typing import Any

from ledgercore.application.ports.clock import Clock
from ledgercore.application.ports.number_allocator import NumberAllocator
from ledgercore.application.ports.repositories import (
    InvoiceRepo,
    QuoteRepo,
    UserRepo,
    WebhookRepo,
)
from ledgercore.application.ports.task_dispatcher import TaskDispatcher
from ledgercore.application.ports.unit_of_work import UnitOfWork
from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.domain.documents.value_objects import DocumentNumber, InvoiceStatus

# A fixed "now" so every time-dependent assertion is deterministic.
FIXED_DATETIME = datetime.datetime(2026, 6, 14, 12, 0, 0, tzinfo=datetime.timezone.utc)
FIXED_DATE = datetime.date(2026, 6, 14)


class FakeClock(Clock):
    """Deterministic clock fixed at 2026-06-14."""

    def __init__(
        self,
        *,
        moment: datetime.datetime = FIXED_DATETIME,
    ) -> None:
        self._moment = moment

    def now(self) -> datetime.datetime:
        return self._moment

    def today(self) -> datetime.date:
        return self._moment.date()


class FakeNumberAllocator(NumberAllocator):
    """Monotonic per-prefix counter; records calls for assertions.

    ``calls`` captures ``(prefix, company_id, year)`` for every allocation so a
    test can assert the use case passed the correct year (from the clock).
    """

    def __init__(self) -> None:
        self._counters: defaultdict[str, int] = defaultdict(int)
        self.calls: list[tuple[str, uuid.UUID, int]] = []

    async def allocate_invoice_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        self.calls.append(("INV", company_id, year))
        self._counters["INV"] += 1
        return DocumentNumber("INV", year, self._counters["INV"])

    async def allocate_quote_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        self.calls.append(("QTE", company_id, year))
        self._counters["QTE"] += 1
        return DocumentNumber("QTE", year, self._counters["QTE"])

    @property
    def invoice_call_count(self) -> int:
        return sum(1 for prefix, _, _ in self.calls if prefix == "INV")

    @property
    def quote_call_count(self) -> int:
        return sum(1 for prefix, _, _ in self.calls if prefix == "QTE")


class FakeTaskDispatcher(TaskDispatcher):
    """Records every dispatched call as a ``(kind, arg)`` tuple in ``calls``.

    The ``kind`` strings are short tags the tests assert on:
    ``"pdf"``, ``"invoice_email"``, ``"quote_email"``, ``"webhook"``.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def dispatch_generate_pdf(self, invoice_id: uuid.UUID) -> None:
        self.calls.append(("pdf", invoice_id))

    async def dispatch_send_invoice_email(self, invoice_id: uuid.UUID) -> None:
        self.calls.append(("invoice_email", invoice_id))

    async def dispatch_send_quote_email(self, quote_id: uuid.UUID) -> None:
        self.calls.append(("quote_email", quote_id))

    async def dispatch_deliver_webhook(
        self, event_type: str, payload_json: str
    ) -> None:
        # Record the event_type so tests can match on ("webhook", "invoice.validated").
        self.calls.append(("webhook", event_type))
        self.calls.append(("webhook_payload", payload_json))


class FakeInvoiceRepo(InvoiceRepo):
    """In-memory invoice store keyed by ``Invoice.id``."""

    def __init__(self) -> None:
        self._store: dict[uuid.UUID, Invoice] = {}

    async def get(self, invoice_id: uuid.UUID) -> Invoice | None:
        return self._store.get(invoice_id)

    async def save(self, invoice: Invoice) -> None:
        self._store[invoice.id] = invoice

    async def list_by_company(
        self,
        company_id: uuid.UUID,
        *,
        status: InvoiceStatus | None = None,
        client_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Invoice]:
        items = [
            inv for inv in self._store.values() if inv.company_id == company_id
        ]
        if status is not None:
            items = [inv for inv in items if inv.status is status]
        if client_id is not None:
            items = [inv for inv in items if inv.client_id == client_id]
        return items[offset : offset + limit]

    async def find_overdue(
        self,
        company_id: uuid.UUID,
        due_before: datetime.date,
    ) -> list[Invoice]:
        return [
            inv
            for inv in self._store.values()
            if inv.company_id == company_id
            and inv.status is InvoiceStatus.SENT
            and inv.due_date < due_before
        ]


class FakeQuoteRepo(QuoteRepo):
    """In-memory quote store keyed by ``Quote.id``."""

    def __init__(self) -> None:
        self._store: dict[uuid.UUID, Quote] = {}

    async def get(self, quote_id: uuid.UUID) -> Quote | None:
        return self._store.get(quote_id)

    async def save(self, quote: Quote) -> None:
        self._store[quote.id] = quote


class FakeUoW(UnitOfWork):
    """In-memory UnitOfWork wiring the invoice and quote repos.

    Tracks ``committed`` / ``rolled_back`` flags so tests can assert that a
    failing use case never committed. ``users`` and ``webhooks`` are not needed
    by the four use cases under test and raise ``NotImplementedError``.
    """

    def __init__(self) -> None:
        self._invoices = FakeInvoiceRepo()
        self._quotes = FakeQuoteRepo()
        self.committed: bool = False
        self.rolled_back: bool = False
        self.commit_count: int = 0

    @property
    def invoices(self) -> InvoiceRepo:
        return self._invoices

    @property
    def quotes(self) -> QuoteRepo:
        return self._quotes

    @property
    def users(self) -> UserRepo:
        raise NotImplementedError("FakeUoW does not provide a user repository")

    @property
    def webhooks(self) -> WebhookRepo:
        raise NotImplementedError("FakeUoW does not provide a webhook repository")

    async def commit(self) -> None:
        self.committed = True
        self.commit_count += 1

    async def rollback(self) -> None:
        self.rolled_back = True

    async def __aenter__(self) -> UnitOfWork:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        # Mirror the production contract: roll back automatically on exception.
        if exc_type is not None:
            await self.rollback()


class CommitOrderRecordingUoW(FakeUoW):
    """A FakeUoW that records a monotonic sequence number at commit time.

    Used to prove post-commit side effects (PDF/webhook dispatch) happen AFTER
    the transaction commits. The shared ``sequence`` list is appended to by both
    this UoW (on commit) and the test's dispatcher wrapper (on dispatch).
    """

    def __init__(self, sequence: list[str]) -> None:
        super().__init__()
        self._sequence = sequence

    async def commit(self) -> None:
        await super().commit()
        self._sequence.append("commit")


class FailingOnCommitUoW(FakeUoW):
    """A FakeUoW whose ``commit`` raises, to assert no post-commit dispatch runs.

    The raise propagates out of the ``async with`` block, so ``__aexit__`` runs
    ``rollback`` and the use case's post-commit dispatch lines are never reached.
    """

    class CommitError(RuntimeError):
        """Distinct error type so tests can match on it precisely."""

    async def commit(self) -> None:
        raise FailingOnCommitUoW.CommitError("commit failed")
