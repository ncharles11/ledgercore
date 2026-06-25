from __future__ import annotations

import uuid

from ledgercore.application.ports.task_dispatcher import TaskDispatcher


class CeleryTaskDispatcher(TaskDispatcher):
    """Enqueue background work using Celery's Redis broker.

    Methods are ``async`` because the port contract requires it (the FastAPI
    layer awaits them), but ``.delay()`` is synchronous — no actual I/O awaited
    here.  A future aioredis-backed broker client would make these truly async.
    """

    async def dispatch_generate_pdf(self, invoice_id: uuid.UUID) -> None:
        from ledgercore.infrastructure.tasks.jobs import generate_pdf_task

        generate_pdf_task.delay(str(invoice_id))

    async def dispatch_send_invoice_email(self, invoice_id: uuid.UUID) -> None:
        from ledgercore.infrastructure.tasks.jobs import send_invoice_email_task

        send_invoice_email_task.delay(str(invoice_id))

    async def dispatch_send_quote_email(self, quote_id: uuid.UUID) -> None:
        from ledgercore.infrastructure.tasks.jobs import send_quote_email_task

        send_quote_email_task.delay(str(quote_id))

    async def dispatch_deliver_webhook(
        self, event_type: str, payload_json: str
    ) -> None:
        from ledgercore.infrastructure.tasks.jobs import deliver_webhook_task

        deliver_webhook_task.delay(event_type, payload_json)
