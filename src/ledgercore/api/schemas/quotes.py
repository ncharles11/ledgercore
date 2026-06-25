from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from pydantic import BaseModel, field_validator

from ledgercore.api.schemas.invoices import (
    DiscountSpecSchema,
    DocumentTotalsSchema,
    LineItemIn,
    LineItemOut,
    MoneySchema,
)

# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class CreateQuoteRequest(BaseModel):
    client_id: uuid.UUID
    issue_date: datetime.date
    valid_until: datetime.date
    lines: list[LineItemIn]
    global_discount: DiscountSpecSchema | None = None
    notes: str = ""

    @field_validator("lines")
    @classmethod
    def at_least_one_line(cls, v: list[LineItemIn]) -> list[LineItemIn]:
        if not v:
            raise ValueError("A quote must have at least one line")
        return v


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class QuoteResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    client_id: uuid.UUID
    status: str
    number: str | None
    issue_date: datetime.date
    valid_until: datetime.date
    lines: list[LineItemOut]
    totals: DocumentTotalsSchema
    notes: str
