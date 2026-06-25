from __future__ import annotations

import asyncio
import base64

from ledgercore.application.ports.mailer import EmailMessage, Mailer


class SendGridMailer(Mailer):
    """Email adapter backed by the SendGrid Web API v3.

    The SendGrid Python SDK is synchronous; we run it in an executor to avoid
    blocking the asyncio event loop.  The caller (Celery task) is responsible
    for retrying on ``SendGridMailer`` exceptions.
    """

    def __init__(self, api_key: str, from_email: str) -> None:
        import sendgrid  # deferred: only available in runtime image

        self._client = sendgrid.SendGridAPIClient(api_key=api_key)
        self._from_email = from_email

    async def send(self, message: EmailMessage) -> None:
        from sendgrid.helpers.mail import (  # deferred import
            Attachment,
            Disposition,
            FileContent,
            FileName,
            FileType,
            Mail,
        )

        mail = Mail(
            from_email=self._from_email,
            to_emails=message.to,
            subject=message.subject,
            html_content=message.body_html,
        )

        if message.attachment_bytes is not None and message.attachment_name is not None:
            encoded = base64.b64encode(message.attachment_bytes).decode()
            attachment = Attachment(
                file_content=FileContent(encoded),
                file_name=FileName(message.attachment_name),
                file_type=FileType("application/pdf"),
                disposition=Disposition("attachment"),
            )
            mail.add_attachment(attachment)

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: self._client.send(mail))
