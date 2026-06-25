from __future__ import annotations

import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ledgercore.application.ports.repositories import (
    InvoiceRepo,
    QuoteRepo,
    UserRepo,
    WebhookRepo,
)
from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.domain.documents.value_objects import InvoiceStatus
from ledgercore.domain.events import WebhookSubscription
from ledgercore.domain.identity.entities import User
from ledgercore.infrastructure.db.mappers import (
    apply_invoice_to_model,
    apply_quote_to_model,
    apply_user_to_model,
    apply_webhook_to_model,
    invoice_orm_to_entity,
    quote_orm_to_entity,
    user_orm_to_entity,
    webhook_orm_to_entity,
)
from ledgercore.infrastructure.db.models import (
    InvoiceModel,
    QuoteModel,
    UserModel,
    WebhookSubscriptionModel,
)


class SqlAlchemyInvoiceRepo(InvoiceRepo):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, invoice_id: uuid.UUID) -> Invoice | None:
        result = await self._session.execute(
            select(InvoiceModel)
            .where(InvoiceModel.id == invoice_id)
            .options(selectinload(InvoiceModel.lines))
        )
        model = result.scalar_one_or_none()
        return invoice_orm_to_entity(model) if model is not None else None

    async def save(self, invoice: Invoice) -> None:
        result = await self._session.execute(
            select(InvoiceModel)
            .where(InvoiceModel.id == invoice.id)
            .options(selectinload(InvoiceModel.lines))
        )
        model = result.scalar_one_or_none()
        if model is None:
            model = InvoiceModel(id=invoice.id)
            self._session.add(model)
        apply_invoice_to_model(invoice, model)
        await self._session.flush()

    async def list_by_company(
        self,
        company_id: uuid.UUID,
        *,
        status: InvoiceStatus | None = None,
        client_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Invoice]:
        stmt = (
            select(InvoiceModel)
            .where(InvoiceModel.company_id == company_id)
            .options(selectinload(InvoiceModel.lines))
            .offset(offset)
            .limit(limit)
            .order_by(InvoiceModel.issue_date.desc())
        )
        if status is not None:
            stmt = stmt.where(InvoiceModel.status == status.value)
        if client_id is not None:
            stmt = stmt.where(InvoiceModel.client_id == client_id)
        result = await self._session.execute(stmt)
        return [invoice_orm_to_entity(m) for m in result.scalars().all()]

    async def find_overdue(
        self, company_id: uuid.UUID, due_before: datetime.date
    ) -> list[Invoice]:
        result = await self._session.execute(
            select(InvoiceModel)
            .where(
                InvoiceModel.company_id == company_id,
                InvoiceModel.status == InvoiceStatus.SENT.value,
                InvoiceModel.due_date < due_before,
            )
            .options(selectinload(InvoiceModel.lines))
        )
        return [invoice_orm_to_entity(m) for m in result.scalars().all()]


class SqlAlchemyQuoteRepo(QuoteRepo):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, quote_id: uuid.UUID) -> Quote | None:
        result = await self._session.execute(
            select(QuoteModel)
            .where(QuoteModel.id == quote_id)
            .options(selectinload(QuoteModel.lines))
        )
        model = result.scalar_one_or_none()
        return quote_orm_to_entity(model) if model is not None else None

    async def save(self, quote: Quote) -> None:
        result = await self._session.execute(
            select(QuoteModel)
            .where(QuoteModel.id == quote.id)
            .options(selectinload(QuoteModel.lines))
        )
        model = result.scalar_one_or_none()
        if model is None:
            model = QuoteModel(id=quote.id)
            self._session.add(model)
        apply_quote_to_model(quote, model)
        await self._session.flush()


class SqlAlchemyUserRepo(UserRepo):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        result = await self._session.execute(
            select(UserModel).where(UserModel.id == user_id)
        )
        model = result.scalar_one_or_none()
        return user_orm_to_entity(model) if model is not None else None

    async def get_by_email(self, email: str) -> User | None:
        result = await self._session.execute(
            select(UserModel).where(UserModel.email == email)
        )
        model = result.scalar_one_or_none()
        return user_orm_to_entity(model) if model is not None else None

    async def save(self, user: User) -> None:
        result = await self._session.execute(
            select(UserModel).where(UserModel.id == user.id)
        )
        model = result.scalar_one_or_none()
        if model is None:
            model = UserModel(id=user.id)
            self._session.add(model)
        apply_user_to_model(user, model)
        await self._session.flush()


class SqlAlchemyWebhookRepo(WebhookRepo):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, subscription_id: uuid.UUID) -> WebhookSubscription | None:
        result = await self._session.execute(
            select(WebhookSubscriptionModel).where(
                WebhookSubscriptionModel.id == subscription_id
            )
        )
        model = result.scalar_one_or_none()
        return webhook_orm_to_entity(model) if model is not None else None

    async def save(self, subscription: WebhookSubscription) -> None:
        result = await self._session.execute(
            select(WebhookSubscriptionModel).where(
                WebhookSubscriptionModel.id == subscription.id
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            model = WebhookSubscriptionModel(id=subscription.id)
            self._session.add(model)
        apply_webhook_to_model(subscription, model)
        await self._session.flush()

    async def list_active_for_event(
        self, company_id: uuid.UUID, event_type: str
    ) -> list[WebhookSubscription]:
        # JSONB @> operator: check if events array contains the event_type string
        from sqlalchemy import cast
        from sqlalchemy.dialects.postgresql import JSONB

        result = await self._session.execute(
            select(WebhookSubscriptionModel).where(
                WebhookSubscriptionModel.company_id == company_id,
                WebhookSubscriptionModel.is_active.is_(True),
                WebhookSubscriptionModel.events.contains(  # type: ignore[attr-defined]
                    cast([event_type], JSONB)
                ),
            )
        )
        return [webhook_orm_to_entity(m) for m in result.scalars().all()]
