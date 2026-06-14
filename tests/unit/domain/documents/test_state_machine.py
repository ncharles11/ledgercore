from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from ledgercore.domain.documents.entities import Invoice, Quote
from ledgercore.domain.documents.state_machine import (
    assert_invoice_editable,
    assert_quote_editable,
    transition_invoice,
    transition_quote,
)
from ledgercore.domain.documents.value_objects import (
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.shared.errors import IllegalTransition, ImmutableDocument

_IS = InvoiceStatus
_QS = QuoteStatus


def _invoice_in(invoice: Invoice, status: InvoiceStatus) -> Invoice:
    return replace(invoice, status=status)


def _quote_in(quote: Quote, status: QuoteStatus) -> Quote:
    return replace(quote, status=status)


# ---------------------------------------------------------------------------
# transition_invoice — valid transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (_IS.SENT, _IS.PAID),
        (_IS.SENT, _IS.OVERDUE),
        (_IS.SENT, _IS.CANCELLED),
        (_IS.OVERDUE, _IS.PAID),
        (_IS.OVERDUE, _IS.CANCELLED),
    ],
)
def test_invoice_valid_transitions(
    draft_invoice: Invoice,
    source: InvoiceStatus,
    target: InvoiceStatus,
) -> None:
    invoice = _invoice_in(draft_invoice, source)
    result = transition_invoice(invoice, target)
    assert result.status is target
    assert result is not invoice


def test_invoice_draft_to_sent_sets_number(
    draft_invoice: Invoice, doc_number: DocumentNumber
) -> None:
    result = transition_invoice(draft_invoice, _IS.SENT, number=doc_number)
    assert result.status is _IS.SENT
    assert result.number == doc_number
    assert result is not draft_invoice


# ---------------------------------------------------------------------------
# transition_invoice — invalid transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (_IS.DRAFT, _IS.PAID),
        (_IS.DRAFT, _IS.OVERDUE),
        (_IS.DRAFT, _IS.CANCELLED),
        (_IS.SENT, _IS.DRAFT),
        (_IS.PAID, _IS.DRAFT),
        (_IS.PAID, _IS.SENT),
        (_IS.PAID, _IS.OVERDUE),
        (_IS.PAID, _IS.CANCELLED),
        (_IS.CANCELLED, _IS.DRAFT),
        (_IS.CANCELLED, _IS.SENT),
        (_IS.CANCELLED, _IS.PAID),
        (_IS.CANCELLED, _IS.OVERDUE),
        (_IS.OVERDUE, _IS.DRAFT),
        (_IS.OVERDUE, _IS.SENT),
    ],
)
def test_invoice_invalid_transitions(
    draft_invoice: Invoice,
    source: InvoiceStatus,
    target: InvoiceStatus,
) -> None:
    invoice = _invoice_in(draft_invoice, source)
    with pytest.raises(IllegalTransition, match=r"is not\s+allowed"):
        transition_invoice(invoice, target)


# ---------------------------------------------------------------------------
# transition_invoice — special SENT/number rules
# ---------------------------------------------------------------------------


def test_invoice_sent_without_number_raises(draft_invoice: Invoice) -> None:
    with pytest.raises(IllegalTransition, match=r"DocumentNumber must be provided"):
        transition_invoice(draft_invoice, _IS.SENT)


def test_invoice_sent_with_explicit_none_raises(draft_invoice: Invoice) -> None:
    with pytest.raises(IllegalTransition, match=r"DocumentNumber must be provided"):
        transition_invoice(draft_invoice, _IS.SENT, number=None)


def test_invoice_non_sent_ignores_number_argument(
    draft_invoice: Invoice, doc_number: DocumentNumber
) -> None:
    # Passing number to SENT→PAID must not raise; the original number persists.
    sent = transition_invoice(draft_invoice, _IS.SENT, number=doc_number)
    paid = transition_invoice(sent, _IS.PAID, number=DocumentNumber("INV", 2026, 99))
    assert paid.status is _IS.PAID
    # number is preserved from the SENT invoice, not overwritten by the arg.
    assert paid.number == doc_number


# ---------------------------------------------------------------------------
# transition_invoice — immutability / functional behaviour
# ---------------------------------------------------------------------------


def test_invoice_original_unchanged_after_transition(
    draft_invoice: Invoice, doc_number: DocumentNumber
) -> None:
    transition_invoice(draft_invoice, _IS.SENT, number=doc_number)
    assert draft_invoice.status is _IS.DRAFT
    assert draft_invoice.number is None


def test_invoice_chained_transitions(
    draft_invoice: Invoice, doc_number: DocumentNumber
) -> None:
    sent = transition_invoice(draft_invoice, _IS.SENT, number=doc_number)
    assert sent.status is _IS.SENT
    overdue = transition_invoice(sent, _IS.OVERDUE)
    assert overdue.status is _IS.OVERDUE
    cancelled = transition_invoice(overdue, _IS.CANCELLED)
    assert cancelled.status is _IS.CANCELLED


def test_invoice_two_transitions_independent(draft_invoice: Invoice) -> None:
    sent = _invoice_in(draft_invoice, _IS.SENT)
    paid = transition_invoice(sent, _IS.PAID)
    cancelled = transition_invoice(sent, _IS.CANCELLED)
    assert paid.status is _IS.PAID
    assert cancelled.status is _IS.CANCELLED
    assert sent.status is _IS.SENT


# ---------------------------------------------------------------------------
# transition_quote — valid transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (_QS.DRAFT, _QS.SENT),
        (_QS.SENT, _QS.ACCEPTED),
        (_QS.SENT, _QS.REJECTED),
        (_QS.SENT, _QS.EXPIRED),
    ],
)
def test_quote_valid_transitions(
    draft_quote: Quote,
    source: QuoteStatus,
    target: QuoteStatus,
) -> None:
    quote = _quote_in(draft_quote, source)
    result = transition_quote(quote, target)
    assert result.status is target
    assert result is not quote


# ---------------------------------------------------------------------------
# transition_quote — invalid transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (_QS.DRAFT, _QS.ACCEPTED),
        (_QS.DRAFT, _QS.REJECTED),
        (_QS.DRAFT, _QS.EXPIRED),
        (_QS.SENT, _QS.DRAFT),
        (_QS.ACCEPTED, _QS.SENT),
        (_QS.ACCEPTED, _QS.REJECTED),
        (_QS.REJECTED, _QS.SENT),
        (_QS.REJECTED, _QS.ACCEPTED),
        (_QS.EXPIRED, _QS.SENT),
        (_QS.EXPIRED, _QS.ACCEPTED),
    ],
)
def test_quote_invalid_transitions(
    draft_quote: Quote,
    source: QuoteStatus,
    target: QuoteStatus,
) -> None:
    quote = _quote_in(draft_quote, source)
    with pytest.raises(IllegalTransition, match=r"is not\s+allowed"):
        transition_quote(quote, target)


def test_quote_original_unchanged_after_transition(draft_quote: Quote) -> None:
    transition_quote(draft_quote, _QS.SENT)
    assert draft_quote.status is _QS.DRAFT


# ---------------------------------------------------------------------------
# assert_invoice_editable
# ---------------------------------------------------------------------------


def test_assert_invoice_editable_draft_ok(draft_invoice: Invoice) -> None:
    assert_invoice_editable(draft_invoice)  # must not raise


@pytest.mark.parametrize(
    "status",
    [_IS.SENT, _IS.PAID, _IS.OVERDUE, _IS.CANCELLED],
)
def test_assert_invoice_editable_non_draft_raises(
    draft_invoice: Invoice, status: InvoiceStatus
) -> None:
    invoice = _invoice_in(draft_invoice, status)
    with pytest.raises(ImmutableDocument, match=str(invoice.id)):
        assert_invoice_editable(invoice)


# ---------------------------------------------------------------------------
# assert_quote_editable
# ---------------------------------------------------------------------------


def test_assert_quote_editable_draft_ok(draft_quote: Quote) -> None:
    assert_quote_editable(draft_quote)  # must not raise


@pytest.mark.parametrize(
    "status",
    [_QS.SENT, _QS.ACCEPTED, _QS.REJECTED, _QS.EXPIRED],
)
def test_assert_quote_editable_non_draft_raises(
    draft_quote: Quote, status: QuoteStatus
) -> None:
    quote = _quote_in(draft_quote, status)
    with pytest.raises(ImmutableDocument, match=str(quote.id)):
        assert_quote_editable(quote)
