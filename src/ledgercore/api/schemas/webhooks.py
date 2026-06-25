from __future__ import annotations

import uuid

from pydantic import BaseModel, field_validator

from ledgercore.domain.events import EventType

_VALID_EVENTS = {e.value for e in EventType}


class WebhookSubscriptionRequest(BaseModel):
    url: str
    secret: str
    events: list[str]

    @field_validator("events")
    @classmethod
    def validate_events(cls, v: list[str]) -> list[str]:
        invalid = [e for e in v if e not in _VALID_EVENTS]
        if invalid:
            raise ValueError(f"Unknown event types: {invalid}")
        if not v:
            raise ValueError("At least one event type is required")
        return v


class WebhookSubscriptionResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    url: str
    events: list[str]
    is_active: bool
