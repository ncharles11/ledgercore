from __future__ import annotations

import uuid
from abc import ABC, abstractmethod


class PdfRenderer(ABC):
    """Port for converting a stored domain document to a PDF binary.

    The concrete adapter (``infrastructure/pdf/weasyprint_renderer.py``) fetches
    the document from the database and renders it from an HTML/CSS template.
    This port is called from Celery worker use cases, not from the HTTP path.
    """

    @abstractmethod
    async def render_invoice(self, invoice_id: uuid.UUID) -> bytes:
        """Return raw PDF bytes for the given invoice."""

    @abstractmethod
    async def render_quote(self, quote_id: uuid.UUID) -> bytes:
        """Return raw PDF bytes for the given quote."""
