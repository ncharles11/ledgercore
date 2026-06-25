from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EmailMessage:
    """Immutable value object representing an outbound email.

    ``attachment_bytes`` must accompany ``attachment_name`` when present;
    both are ``None`` for plain notification emails.
    """

    to: str
    subject: str
    body_html: str
    attachment_name: str | None = field(default=None)
    attachment_bytes: bytes | None = field(default=None)


class Mailer(ABC):
    """Port for delivering email (concrete adapter uses the SendGrid API).

    ``send`` is fire-and-forget from the caller's perspective; the adapter is
    responsible for raising a concrete exception on delivery failure so the
    Celery task can retry with exponential back-off.
    """

    @abstractmethod
    async def send(self, message: EmailMessage) -> None:
        """Deliver ``message`` to its recipient."""
