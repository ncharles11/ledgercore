from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.api.composition import get_convert_quote_uc, get_create_quote_uc
from ledgercore.api.deps import get_session, require_any_authenticated, require_owner_or_manager
from ledgercore.api.routers.v1.invoices import _discount_from_schema, _to_money
from ledgercore.api.schemas.invoices import DiscountSpecSchema, DocumentTotalsSchema, LineItemOut
from ledgercore.api.schemas.quotes import CreateQuoteRequest, QuoteResponse
from ledgercore.application.quotes.convert_quote_to_invoice import (
    ConvertQuoteToInvoice,
    ConvertQuoteToInvoiceCommand,
)
from ledgercore.application.quotes.create_quote import CreateQuote, CreateQuoteCommand, LineItemInput
from ledgercore.domain.documents.calculation import compute_document_totals
from ledgercore.domain.documents.entities import Quote
from ledgercore.domain.documents.value_objects import DiscountType
from ledgercore.domain.identity.entities import User
from ledgercore.domain.shared.vat import VatRate
from ledgercore.infrastructure.db.repositories import SqlAlchemyQuoteRepo

router = APIRouter(prefix="/quotes", tags=["quotes"])


def _quote_to_response(quote: Quote) -> QuoteResponse:
    totals = compute_document_totals(
        quote.lines,
        global_discount=quote.global_discount,
        currency=quote.currency,
    )
    return QuoteResponse(
        id=quote.id,
        company_id=quote.company_id,
        client_id=quote.client_id,
        status=quote.status.value,
        number=str(quote.number) if quote.number else None,
        issue_date=quote.issue_date,
        valid_until=quote.valid_until,
        lines=[
            LineItemOut(
                id=line.id,
                description=line.description,
                quantity=line.quantity,
                unit_price=_to_money(line.unit_price),
                vat_rate=line.vat_rate.name,
                discount=(
                    DiscountSpecSchema(type=line.discount.type.value, value=line.discount.value)
                    if line.discount
                    else None
                ),
            )
            for line in quote.lines
        ],
        totals=DocumentTotalsSchema(
            lines_ht=_to_money(totals.lines_ht),
            global_discount_amount=_to_money(totals.global_discount_amount),
            net_ht=_to_money(totals.net_ht),
            total_vat=_to_money(totals.total_vat),
            total_ttc=_to_money(totals.total_ttc),
        ),
        notes=quote.notes,
    )


@router.get("", response_model=list[QuoteResponse])
async def list_quotes(
    offset: int = 0,
    limit: int = 20,
    user: User = Depends(require_any_authenticated),
    session: AsyncSession = Depends(get_session),
) -> list[QuoteResponse]:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from ledgercore.infrastructure.db.models import QuoteModel
    from ledgercore.infrastructure.db.mappers import quote_orm_to_entity

    result = await session.execute(
        select(QuoteModel)
        .where(QuoteModel.company_id == user.company_id)
        .options(selectinload(QuoteModel.lines))
        .offset(offset)
        .limit(min(limit, 100))
        .order_by(QuoteModel.issue_date.desc())
    )
    return [_quote_to_response(quote_orm_to_entity(m)) for m in result.scalars().all()]


@router.post("", response_model=QuoteResponse, status_code=201)
async def create_quote(
    body: CreateQuoteRequest,
    user: User = Depends(require_owner_or_manager),
    uc: CreateQuote = Depends(get_create_quote_uc),
    session: AsyncSession = Depends(get_session),
) -> QuoteResponse:
    cmd = CreateQuoteCommand(
        company_id=user.company_id,
        client_id=body.client_id,
        issue_date=body.issue_date,
        valid_until=body.valid_until,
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

    repo = SqlAlchemyQuoteRepo(session)
    quote = await repo.get(result.quote_id)
    assert quote is not None
    return _quote_to_response(quote)


@router.get("/{quote_id}", response_model=QuoteResponse)
async def get_quote(
    quote_id: uuid.UUID,
    user: User = Depends(require_any_authenticated),
    session: AsyncSession = Depends(get_session),
) -> QuoteResponse:
    repo = SqlAlchemyQuoteRepo(session)
    quote = await repo.get(quote_id)
    if quote is None or quote.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Quote not found")
    return _quote_to_response(quote)


@router.post("/{quote_id}/convert", response_model=dict[str, str])
async def convert_to_invoice(
    quote_id: uuid.UUID,
    body: dict[str, str],
    user: User = Depends(require_owner_or_manager),
    uc: ConvertQuoteToInvoice = Depends(get_convert_quote_uc),
) -> dict[str, str]:
    import datetime

    due_date_raw = body.get("due_date")
    if due_date_raw is None:
        raise HTTPException(status_code=422, detail="due_date is required")
    try:
        due_date = datetime.date.fromisoformat(due_date_raw)
    except ValueError:
        raise HTTPException(status_code=422, detail="due_date must be ISO 8601 (YYYY-MM-DD)")

    result = await uc.execute(
        ConvertQuoteToInvoiceCommand(
            quote_id=quote_id,
            company_id=user.company_id,
            due_date=due_date,
        )
    )
    return {"invoice_id": str(result.invoice_id), "status": result.status}
