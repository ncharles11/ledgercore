from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.application.ports.pdf_renderer import PdfRenderer
from ledgercore.domain.documents.calculation import compute_document_totals
from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.infrastructure.db.repositories import (
    SqlAlchemyInvoiceRepo,
    SqlAlchemyQuoteRepo,
)


class WeasyPrintRenderer(PdfRenderer):
    """PDF adapter that fetches the document from the DB then renders via WeasyPrint.

    WeasyPrint is a synchronous library that links to native cairo/pango
    (reason the base image is python:3.11-slim and NOT Alpine — see Dockerfile).
    We therefore run the sync call inside ``run_in_executor`` to avoid blocking
    the asyncio event loop.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # Public port methods
    # ------------------------------------------------------------------

    async def render_invoice(self, invoice_id: uuid.UUID) -> bytes:
        repo = SqlAlchemyInvoiceRepo(self._session)
        invoice = await repo.get(invoice_id)
        if invoice is None:
            raise ValueError(f"Invoice {invoice_id} not found")
        html = _render_invoice_html(invoice)
        return await _to_pdf(html)

    async def render_quote(self, quote_id: uuid.UUID) -> bytes:
        repo = SqlAlchemyQuoteRepo(self._session)
        quote = await repo.get(quote_id)
        if quote is None:
            raise ValueError(f"Quote {quote_id} not found")
        html = _render_quote_html(quote)
        return await _to_pdf(html)


# ---------------------------------------------------------------------------
# Sync helper — runs in executor so it doesn't block the event loop
# ---------------------------------------------------------------------------


async def _to_pdf(html: str) -> bytes:
    from weasyprint import HTML  # deferred: only available in runtime image

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: HTML(string=html).write_pdf())


# ---------------------------------------------------------------------------
# Minimal HTML templates
# ---------------------------------------------------------------------------

_CSS = """
body { font-family: sans-serif; font-size: 13px; color: #222; margin: 40px; }
h1 { font-size: 22px; }
table { width: 100%; border-collapse: collapse; margin-top: 16px; }
th, td { border: 1px solid #ccc; padding: 6px 10px; text-align: left; }
th { background: #f5f5f5; }
.totals { margin-top: 16px; text-align: right; }
.totals td { border: none; }
"""


def _fmt(amount: Decimal, currency: str = "EUR") -> str:
    return f"{amount:,.2f} {currency}"


def _render_invoice_html(invoice: Invoice) -> str:
    totals = compute_document_totals(
        invoice.lines,
        global_discount=invoice.global_discount,
        currency=invoice.currency,
    )
    number_str = str(invoice.number) if invoice.number else "DRAFT"
    rows = "".join(
        f"<tr>"
        f"<td>{line.description}</td>"
        f"<td>{line.quantity}</td>"
        f"<td>{_fmt(line.unit_price.amount, line.unit_price.currency)}</td>"
        f"<td>{line.vat_rate.display_name}</td>"
        f"</tr>"
        for line in invoice.lines
    )
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>{_CSS}</style></head>
<body>
<h1>Invoice {number_str}</h1>
<p>Issue date: {invoice.issue_date} — Due date: {invoice.due_date}</p>
<p>Status: {invoice.status.value}</p>
<table>
  <thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>VAT</th></tr></thead>
  <tbody>{rows}</tbody>
</table>
<div class="totals">
  <table>
    <tr><td>Total HT</td><td>{_fmt(totals.total_ht.amount, invoice.currency)}</td></tr>
    <tr><td>Total VAT</td><td>{_fmt(totals.total_vat.amount, invoice.currency)}</td></tr>
    <tr><td><strong>Total TTC</strong></td>
        <td><strong>{_fmt(totals.total_ttc.amount, invoice.currency)}</strong></td></tr>
  </table>
</div>
</body></html>"""


def _render_quote_html(quote: Quote) -> str:
    totals = compute_document_totals(
        quote.lines,
        global_discount=quote.global_discount,
        currency=quote.currency,
    )
    number_str = str(quote.number) if quote.number else "DRAFT"
    rows = "".join(
        f"<tr>"
        f"<td>{line.description}</td>"
        f"<td>{line.quantity}</td>"
        f"<td>{_fmt(line.unit_price.amount, line.unit_price.currency)}</td>"
        f"<td>{line.vat_rate.display_name}</td>"
        f"</tr>"
        for line in quote.lines
    )
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>{_CSS}</style></head>
<body>
<h1>Quote {number_str}</h1>
<p>Issue date: {quote.issue_date} — Valid until: {quote.valid_until}</p>
<p>Status: {quote.status.value}</p>
<table>
  <thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>VAT</th></tr></thead>
  <tbody>{rows}</tbody>
</table>
<div class="totals">
  <table>
    <tr><td>Total HT</td><td>{_fmt(totals.total_ht.amount, quote.currency)}</td></tr>
    <tr><td>Total VAT</td><td>{_fmt(totals.total_vat.amount, quote.currency)}</td></tr>
    <tr><td><strong>Total TTC</strong></td>
        <td><strong>{_fmt(totals.total_ttc.amount, quote.currency)}</strong></td></tr>
  </table>
</div>
</body></html>"""
