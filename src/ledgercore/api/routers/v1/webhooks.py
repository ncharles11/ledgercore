from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.api.deps import get_session, require_owner_or_manager
from ledgercore.api.schemas.webhooks import WebhookSubscriptionRequest, WebhookSubscriptionResponse
from ledgercore.domain.events import EventType, WebhookSubscription
from ledgercore.domain.identity.entities import User
from ledgercore.infrastructure.db.repositories import SqlAlchemyWebhookRepo

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("", response_model=WebhookSubscriptionResponse, status_code=201)
async def create_webhook(
    body: WebhookSubscriptionRequest,
    user: User = Depends(require_owner_or_manager),
    session: AsyncSession = Depends(get_session),
) -> WebhookSubscriptionResponse:
    subscription = WebhookSubscription(
        id=uuid.uuid4(),
        company_id=user.company_id,
        url=body.url,
        secret=body.secret,
        events=frozenset(EventType(e) for e in body.events),
        is_active=True,
    )
    repo = SqlAlchemyWebhookRepo(session)
    await repo.save(subscription)
    await session.commit()
    return _to_response(subscription)


@router.get("", response_model=list[WebhookSubscriptionResponse])
async def list_webhooks(
    user: User = Depends(require_owner_or_manager),
    session: AsyncSession = Depends(get_session),
) -> list[WebhookSubscriptionResponse]:
    from sqlalchemy import select

    from ledgercore.infrastructure.db.mappers import webhook_orm_to_entity
    from ledgercore.infrastructure.db.models import WebhookSubscriptionModel

    result = await session.execute(
        select(WebhookSubscriptionModel).where(
            WebhookSubscriptionModel.company_id == user.company_id
        )
    )
    return [_to_response(webhook_orm_to_entity(m)) for m in result.scalars().all()]


@router.delete("/{subscription_id}", status_code=204)
async def deactivate_webhook(
    subscription_id: uuid.UUID,
    user: User = Depends(require_owner_or_manager),
    session: AsyncSession = Depends(get_session),
) -> None:
    import dataclasses

    repo = SqlAlchemyWebhookRepo(session)
    sub = await repo.get_by_id(subscription_id)
    if sub is None or sub.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Subscription not found")
    await repo.save(dataclasses.replace(sub, is_active=False))
    await session.commit()


def _to_response(sub: WebhookSubscription) -> WebhookSubscriptionResponse:
    return WebhookSubscriptionResponse(
        id=sub.id,
        company_id=sub.company_id,
        url=sub.url,
        events=[e.value for e in sub.events],
        is_active=sub.is_active,
    )
