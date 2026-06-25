from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum


class EventType(Enum):
    """Domain event types propagated to third-party webhooks (requirements §5.3)."""

    INVOICE_CREATED = "invoice.created"
    INVOICE_VALIDATED = "invoice.validated"
    INVOICE_PAID = "invoice.paid"
    INVOICE_OVERDUE = "invoice.overdue"
    INVOICE_CANCELLED = "invoice.cancelled"
    QUOTE_CREATED = "quote.created"
    QUOTE_SENT = "quote.sent"
    QUOTE_ACCEPTED = "quote.accepted"
    QUOTE_REJECTED = "quote.rejected"
    QUOTE_EXPIRED = "quote.expired"


@dataclass(frozen=True)
class WebhookSubscription:
    """A third-party URL registered to receive domain events (requirements §5.3).

    The HMAC-SHA256 signature is computed from ``secret`` by the infrastructure
    adapter (``infrastructure/webhooks/hmac_publisher.py``); the domain only
    stores the subscription data.
    """

    id: uuid.UUID
    company_id: uuid.UUID
    url: str
    secret: str                         # shared secret for HMAC-SHA256 signing
    events: frozenset[EventType]
    is_active: bool = field(default=True)
