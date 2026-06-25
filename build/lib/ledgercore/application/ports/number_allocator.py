from __future__ import annotations

import uuid
from abc import ABC, abstractmethod

from ledgercore.domain.documents.value_objects import DocumentNumber


class NumberAllocator(ABC):
    """Port for acquiring gap-free sequential document numbers (requirements §5.2).

    The concrete adapter (``infrastructure/db/numbering.py``) uses a per-company
    counter row with ``SELECT … FOR UPDATE`` to guarantee gap-free allocation
    even under concurrent ``POST /invoices/{id}/validate`` requests.

    Allocation **must be called inside an open UnitOfWork transaction** so that
    the lock is held until the invoice is persisted and the transaction commits.
    The infrastructure composition root wires both adapters to the same
    SQLAlchemy async session.
    """

    @abstractmethod
    async def allocate_invoice_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        """Return the next ``INV-{year}-{seq}`` number for (company, year)."""

    @abstractmethod
    async def allocate_quote_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        """Return the next ``QTE-{year}-{seq}`` number for (company, year)."""
