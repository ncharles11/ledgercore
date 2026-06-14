from __future__ import annotations

import uuid
from abc import ABC, abstractmethod


class TaskDispatcher(ABC):
    """Port for enqueuing background work (concrete adapter uses Celery + Redis).

    Methods accept only primitive identifiers — never domain objects — so that
    Celery retries are always safe: the worker re-loads the current entity state
    from the database through its own use case (requirements §5.4 principle).

    All methods are ``async`` because the Redis LPUSH used by the Celery broker
    client (``aioredis`` / ``redis-py`` async) is an I/O operation.
    """

    @abstractmethod
    async def dispatch_generate_pdf(self, invoice_id: uuid.UUID) -> None:
        """Enqueue PDF generation for an invoice that has just been validated."""

    @abstractmethod
    async def dispatch_send_invoice_email(self, invoice_id: uuid.UUID) -> None:
        """Enqueue email delivery (with PDF attachment) for a validated invoice."""

    @abstractmethod
    async def dispatch_send_quote_email(self, quote_id: uuid.UUID) -> None:
        """Enqueue email delivery for a sent quote."""

    @abstractmethod
    async def dispatch_deliver_webhook(
        self,
        event_type: str,
        payload_json: str,
    ) -> None:
        """Enqueue outbound webhook delivery with HMAC-SHA256 signing.

        ``payload_json`` is a pre-serialised JSON string so the dispatcher port
        remains free of serialisation concerns.
        """
