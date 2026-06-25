from __future__ import annotations

import uuid

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.application.ports.number_allocator import NumberAllocator
from ledgercore.domain.documents.value_objects import DocumentNumber
from ledgercore.infrastructure.db.models import DocumentCounterModel


class SqlAlchemyNumberAllocator(NumberAllocator):
    """Gap-free sequential numbering using a PostgreSQL upsert.

    ``INSERT … ON CONFLICT DO UPDATE … RETURNING`` is atomic: if the
    surrounding transaction rolls back the counter is rolled back too, so no
    sequence gaps are created by aborted transactions.  The shared *session*
    keeps this operation within the same transaction as the invoice save, so
    the allocated number cannot be reused by a concurrent request.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _allocate(self, company_id: uuid.UUID, year: int, prefix: str) -> int:
        stmt = (
            pg_insert(DocumentCounterModel)
            .values(company_id=company_id, year=year, prefix=prefix, last_sequence=1)
            .on_conflict_do_update(
                index_elements=["company_id", "year", "prefix"],
                set_={"last_sequence": DocumentCounterModel.last_sequence + 1},
            )
            .returning(DocumentCounterModel.last_sequence)
        )
        result = await self._session.execute(stmt)
        seq: int = result.scalar_one()
        return seq

    async def allocate_invoice_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        seq = await self._allocate(company_id, year, "INV")
        return DocumentNumber(prefix="INV", year=year, sequence=seq)

    async def allocate_quote_number(
        self, company_id: uuid.UUID, year: int
    ) -> DocumentNumber:
        seq = await self._allocate(company_id, year, "QTE")
        return DocumentNumber(prefix="QTE", year=year, sequence=seq)
