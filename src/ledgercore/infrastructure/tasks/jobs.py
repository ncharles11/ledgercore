from __future__ import annotations

import asyncio
import contextlib
import uuid

from ledgercore.infrastructure.tasks.celery_app import celery_app


def _run(coro):
    """Run an async coroutine from a synchronous Celery task."""
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# PDF generation
# ---------------------------------------------------------------------------


@celery_app.task(
    name="ledgercore.generate_pdf",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def generate_pdf_task(self, invoice_id_str: str) -> None:  # type: ignore[misc]
    async def _inner() -> None:
        from ledgercore.infrastructure.db.session import get_session_factory
        from ledgercore.infrastructure.pdf.weasyprint_renderer import WeasyPrintRenderer

        session_factory = get_session_factory()
        async with session_factory() as session:
            renderer = WeasyPrintRenderer(session)
            await renderer.render_invoice(uuid.UUID(invoice_id_str))
            # TODO: persist pdf_bytes to object storage and enqueue email

    try:
        _run(_inner())
    except Exception as exc:
        raise self.retry(exc=exc) from exc


# ---------------------------------------------------------------------------
# Invoice email
# ---------------------------------------------------------------------------


@celery_app.task(
    name="ledgercore.send_invoice_email",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def send_invoice_email_task(self, invoice_id_str: str) -> None:  # type: ignore[misc]
    async def _inner() -> None:
        from ledgercore.application.ports.mailer import EmailMessage
        from ledgercore.config import get_settings
        from ledgercore.infrastructure.db.repositories import SqlAlchemyInvoiceRepo
        from ledgercore.infrastructure.db.session import get_session_factory
        from ledgercore.infrastructure.email.sendgrid_mailer import SendGridMailer
        from ledgercore.infrastructure.pdf.weasyprint_renderer import WeasyPrintRenderer

        settings = get_settings()
        session_factory = get_session_factory()
        async with session_factory() as session:
            repo = SqlAlchemyInvoiceRepo(session)
            invoice = await repo.get(uuid.UUID(invoice_id_str))
            if invoice is None:
                return

            renderer = WeasyPrintRenderer(session)
            pdf_bytes = await renderer.render_invoice(invoice.id)

            mailer = SendGridMailer(
                api_key=settings.sendgrid_api_key,
                from_email=settings.sendgrid_from_email,
            )
            number_str = str(invoice.number) if invoice.number else invoice_id_str
            await mailer.send(
                EmailMessage(
                    to=str(invoice.client_id),  # replace with real client email lookup
                    subject=f"Your invoice {number_str}",
                    body_html=f"<p>Please find your invoice {number_str} attached.</p>",
                    attachment_name=f"invoice-{number_str}.pdf",
                    attachment_bytes=pdf_bytes,
                )
            )

    try:
        _run(_inner())
    except Exception as exc:
        raise self.retry(exc=exc) from exc


# ---------------------------------------------------------------------------
# Quote email
# ---------------------------------------------------------------------------


@celery_app.task(
    name="ledgercore.send_quote_email",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def send_quote_email_task(self, quote_id_str: str) -> None:  # type: ignore[misc]
    async def _inner() -> None:
        from ledgercore.application.ports.mailer import EmailMessage
        from ledgercore.config import get_settings
        from ledgercore.infrastructure.db.repositories import SqlAlchemyQuoteRepo
        from ledgercore.infrastructure.db.session import get_session_factory
        from ledgercore.infrastructure.email.sendgrid_mailer import SendGridMailer
        from ledgercore.infrastructure.pdf.weasyprint_renderer import WeasyPrintRenderer

        settings = get_settings()
        session_factory = get_session_factory()
        async with session_factory() as session:
            repo = SqlAlchemyQuoteRepo(session)
            quote = await repo.get(uuid.UUID(quote_id_str))
            if quote is None:
                return

            renderer = WeasyPrintRenderer(session)
            pdf_bytes = await renderer.render_quote(quote.id)

            mailer = SendGridMailer(
                api_key=settings.sendgrid_api_key,
                from_email=settings.sendgrid_from_email,
            )
            number_str = str(quote.number) if quote.number else quote_id_str
            await mailer.send(
                EmailMessage(
                    to=str(quote.client_id),
                    subject=f"Your quote {number_str}",
                    body_html=f"<p>Please find your quote {number_str} attached.</p>",
                    attachment_name=f"quote-{number_str}.pdf",
                    attachment_bytes=pdf_bytes,
                )
            )

    try:
        _run(_inner())
    except Exception as exc:
        raise self.retry(exc=exc) from exc


# ---------------------------------------------------------------------------
# Outbound webhook delivery
# ---------------------------------------------------------------------------


@celery_app.task(
    name="ledgercore.deliver_webhook",
    bind=True,
    max_retries=5,
    default_retry_delay=10,
)
def deliver_webhook_task(self, event_type: str, payload_json: str) -> None:  # type: ignore[misc]
    import hashlib
    import hmac
    import time

    import httpx

    async def _inner() -> None:
        from ledgercore.infrastructure.db.repositories import SqlAlchemyWebhookRepo
        from ledgercore.infrastructure.db.session import get_session_factory

        session_factory = get_session_factory()
        async with session_factory() as session:
            repo = SqlAlchemyWebhookRepo(session)
            # Extract company_id from payload JSON
            import json

            payload = json.loads(payload_json)
            company_id_str = payload.get("company_id")
            if company_id_str is None:
                return
            company_id = uuid.UUID(company_id_str)

            subscriptions = await repo.list_active_for_event(company_id, event_type)

        payload_bytes = payload_json.encode()
        timestamp = str(int(time.time()))

        async with httpx.AsyncClient(timeout=10.0) as client:
            for sub in subscriptions:
                signature = hmac.new(
                    sub.secret.encode(),
                    msg=f"{timestamp}.{payload_json}".encode(),
                    digestmod=hashlib.sha256,
                ).hexdigest()
                # Non-fatal per-subscription failure; the task is retried as a whole.
                with contextlib.suppress(httpx.HTTPError):
                    await client.post(
                        sub.url,
                        content=payload_bytes,
                        headers={
                            "Content-Type": "application/json",
                            "X-LedgerCore-Signature": f"t={timestamp},v1={signature}",
                            "X-LedgerCore-Event": event_type,
                        },
                    )

    try:
        _run(_inner())
    except Exception as exc:
        raise self.retry(exc=exc) from exc


# ---------------------------------------------------------------------------
# Beat: daily overdue check
# ---------------------------------------------------------------------------


@celery_app.task(name="ledgercore.run_overdue_check")
def run_overdue_check() -> None:  # type: ignore[misc]
    """Placeholder for the daily job that marks SENT invoices as OVERDUE."""
    # Full implementation wires the MarkOverdueInvoices use case (next milestone).
    pass
