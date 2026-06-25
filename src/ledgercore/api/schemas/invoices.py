from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, field_validator

from ledgercore.domain.shared.vat import VatRate

# ---------------------------------------------------------------------------
# Shared value-object schemas
# ---------------------------------------------------------------------------

_VAT_NAMES = {m.name for m in VatRate}
_DISCOUNT_TYPES = {"percentage", "fixed"}


class MoneySchema(BaseModel):
    amount: Decimal
    currency: str


class DiscountSpecSchema(BaseModel):
    type: str  # "percentage" | "fixed"
    value: Decimal

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in _DISCOUNT_TYPES:
            raise ValueError(f"discount type must be one of {sorted(_DISCOUNT_TYPES)}")
        return v


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class LineItemIn(BaseModel):
    description: str
    quantity: Decimal
    unit_price: Decimal
    vat_rate: str  # VatRate enum name, e.g. "STANDARD"
    currency: str = "EUR"
    discount: DiscountSpecSchema | None = None

    @field_validator("vat_rate")
    @classmethod
    def validate_vat_rate(cls, v: str) -> str:
        if v not in _VAT_NAMES:
            raise ValueError(f"vat_rate must be one of {sorted(_VAT_NAMES)}")
        return v


class CreateInvoiceRequest(BaseModel):
    client_id: uuid.UUID
    issue_date: datetime.date
    due_date: datetime.date
    lines: list[LineItemIn]
    global_discount: DiscountSpecSchema | None = None
    notes: str = ""

    @field_validator("lines")
    @classmethod
    def at_least_one_line(cls, v: list[LineItemIn]) -> list[LineItemIn]:
        if not v:
            raise ValueError("An invoice must have at least one line")
        return v


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class LineItemOut(BaseModel):
    id: uuid.UUID
    description: str
    quantity: Decimal
    unit_price: MoneySchema
    vat_rate: str
    discount: DiscountSpecSchema | None


class DocumentTotalsSchema(BaseModel):
    lines_ht: MoneySchema
    global_discount_amount: MoneySchema
    net_ht: MoneySchema
    total_vat: MoneySchema
    total_ttc: MoneySchema


class InvoiceResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    client_id: uuid.UUID
    status: str
    number: str | None
    issue_date: datetime.date
    due_date: datetime.date
    lines: list[LineItemOut]
    totals: DocumentTotalsSchema
    notes: str


class ValidateInvoiceResponse(BaseModel):
    invoice_id: uuid.UUID
    number: str
    status: str
