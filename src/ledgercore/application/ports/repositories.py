from __future__ import annotations

import datetime
import uuid
from abc import ABC, abstractmethod

from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.domain.documents.value_objects import InvoiceStatus
from ledgercore.domain.events import WebhookSubscription
from ledgercore.domain.identity.entities import User


class InvoiceRepo(ABC):
    """Abstract repository for ``Invoice`` aggregate root."""

    @abstractmethod
    async def get(self, invoice_id: uuid.UUID) -> Invoice | None:
        """Return the invoice with ``invoice_id``, or ``None`` if absent."""

    @abstractmethod
    async def save(self, invoice: Invoice) -> None:
        """Persist a new or updated invoice (upsert within the current UoW)."""

    @abstractmethod
    async def list_by_company(
        self,
        company_id: uuid.UUID,
        *,
        status: InvoiceStatus | None = None,
        client_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Invoice]:
        """Return a filtered, paginated list of invoices for ``company_id``."""

    @abstractmethod
    async def find_overdue(
        self,
        company_id: uuid.UUID,
        due_before: datetime.date,
    ) -> list[Invoice]:
        """Return SENT invoices whose ``due_date`` is strictly before ``due_before``."""


class QuoteRepo(ABC):
    """Abstract repository for ``Quote`` aggregate root."""

    @abstractmethod
    async def get(self, quote_id: uuid.UUID) -> Quote | None:
        """Return the quote with ``quote_id``, or ``None`` if absent."""

    @abstractmethod
    async def save(self, quote: Quote) -> None:
        """Persist a new or updated quote."""


class UserRepo(ABC):
    """Abstract repository for ``User`` aggregate root."""

    @abstractmethod
    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Return the user with ``user_id``, or ``None`` if absent."""

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None:
        """Return the user with ``email``, or ``None`` if absent."""

    @abstractmethod
    async def save(self, user: User) -> None:
        """Persist a new or updated user."""


class WebhookRepo(ABC):
    """Abstract repository for ``WebhookSubscription``."""

    @abstractmethod
    async def get_by_id(
        self, subscription_id: uuid.UUID
    ) -> WebhookSubscription | None:
        """Return the subscription with ``subscription_id``, or ``None``."""

    @abstractmethod
    async def save(self, subscription: WebhookSubscription) -> None:
        """Persist a new or updated subscription."""

    @abstractmethod
    async def list_active_for_event(
        self, company_id: uuid.UUID, event_type: str
    ) -> list[WebhookSubscription]:
        """Return active subscriptions for (company, event_type) to fan-out to."""
