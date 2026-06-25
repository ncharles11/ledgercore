from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.api.composition import get_create_invoice_uc, get_validate_invoice_uc
from ledgercore.api.deps import get_session, require_any_authenticated, require_owner_or_manager
from ledgercore.api.schemas.invoices import (
    CreateInvoiceRequest,
    DiscountSpecSchema,
    DocumentTotalsSchema,
    InvoiceResponse,
    LineItemOut,
    MoneySchema,
    ValidateInvoiceResponse,
)
from ledgercore.application.invoices.create_invoice import (
    CreateInvoice,
    CreateInvoiceCommand,
    LineItemInput,
)
from ledgercore.application.invoices.validate_invoice import ValidateInvoice, ValidateInvoiceCommand
from ledgercore.domain.documents.calculation import compute_document_totals
from ledgercore.domain.documents.entities import Invoice
from ledgercore.domain.documents.value_objects import DiscountSpec, DiscountType, InvoiceStatus
from ledgercore.domain.identity.entities import User
from ledgercore.domain.shared.vat import VatRate
from ledgercore.infrastructure.db.repositories import SqlAlchemyInvoiceRepo

router = APIRouter(prefix="/invoices", tags=["invoices"])


# ---------------------------------------------------------------------------
# Serialisation helper
# ---------------------------------------------------------------------------


def _to_money(m: object) -> MoneySchema:
    from ledgercore.domain.shared.money import Money

    assert isinstance(m, Money)
    return MoneySchema(amount=m.amount, currency=m.currency)


def _to_response(invoice: Invoice) -> InvoiceResponse:
    totals = compute_document_totals(
        invoice.lines,
        global_discount=invoice.global_discount,
        currency=invoice.currency,
    )
    return InvoiceResponse(
        id=invoice.id,
        company_id=invoice.company_id,
        client_id=invoice.client_id,
        status=invoice.status.value,
        number=str(invoice.number) if invoice.number else None,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        lines=[
            LineItemOut(
                id=line.id,
                description=line.description,
                quantity=line.quantity,
                unit_price=_to_money(line.unit_price),
                vat_rate=line.vat_rate.name,
                discount=(
                    DiscountSpecSchema(
                        type=line.discount.type.value,
                        value=line.discount.value,
                    )
                    if line.discount
                    else None
                ),
            )
            for line in invoice.lines
        ],
        totals=DocumentTotalsSchema(
            lines_ht=_to_money(totals.lines_ht),
            global_discount_amount=_to_money(totals.global_discount_amount),
            net_ht=_to_money(totals.net_ht),
            total_vat=_to_money(totals.total_vat),
            total_ttc=_to_money(totals.total_ttc),
        ),
        notes=invoice.notes,
    )


def _discount_from_schema(s: DiscountSpecSchema | None) -> DiscountSpec | None:
    if s is None:
        return None
    return DiscountSpec(type=DiscountType(s.type), value=s.value)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("", response_model=list[InvoiceResponse])
async def list_invoices(
    status: str | None = None,
    client_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 20,
    user: User = Depends(require_any_authenticated),
    session: AsyncSession = Depends(get_session),
) -> list[InvoiceResponse]:
    invoice_status: InvoiceStatus | None = None
    if status is not None:
        try:
            invoice_status = InvoiceStatus(status)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Unknown status: {status!r}")

    repo = SqlAlchemyInvoiceRepo(session)
    invoices = await repo.list_by_company(
        user.company_id,
        status=invoice_status,
        client_id=client_id,
        offset=offset,
        limit=min(limit, 100),
    )
    return [_to_response(inv) for inv in invoices]


@router.post("", response_model=InvoiceResponse, status_code=201)
async def create_invoice(
    body: CreateInvoiceRequest,
    user: User = Depends(require_owner_or_manager),
    uc: CreateInvoice = Depends(get_create_invoice_uc),
    session: AsyncSession = Depends(get_session),
) -> InvoiceResponse:
    cmd = CreateInvoiceCommand(
        company_id=user.company_id,
        client_id=body.client_id,
        issue_date=body.issue_date,
        due_date=body.due_date,
        lines=tuple(
            LineItemInput(
                description=li.description,
                quantity=li.quantity,
                unit_price=li.unit_price,
                vat_rate=VatRate[li.vat_rate],
                currency=li.currency,
                discount=_discount_from_schema(li.discount),
            )
            for li in body.lines
        ),
        global_discount=_discount_from_schema(body.global_discount),
        notes=body.notes,
    )
    result = await uc.execute(cmd)

    repo = SqlAlchemyInvoiceRepo(session)
    invoice = await repo.get(result.invoice_id)
    assert invoice is not None
    return _to_response(invoice)


@router.get("/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(
    invoice_id: uuid.UUID,
    user: User = Depends(require_any_authenticated),
    session: AsyncSession = Depends(get_session),
) -> InvoiceResponse:
    repo = SqlAlchemyInvoiceRepo(session)
    invoice = await repo.get(invoice_id)
    if invoice is None or invoice.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _to_response(invoice)


@router.post("/{invoice_id}/validate", response_model=ValidateInvoiceResponse)
async def validate_invoice(
    invoice_id: uuid.UUID,
    user: User = Depends(require_owner_or_manager),
    uc: ValidateInvoice = Depends(get_validate_invoice_uc),
) -> ValidateInvoiceResponse:
    cmd = ValidateInvoiceCommand(
        invoice_id=invoice_id,
        company_id=user.company_id,
    )
    result = await uc.execute(cmd)
    return ValidateInvoiceResponse(
        invoice_id=result.invoice_id,
        number=result.number,
        status=result.status,
    )
