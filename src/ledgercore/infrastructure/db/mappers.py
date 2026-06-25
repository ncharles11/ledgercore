from __future__ import annotations

import uuid
from decimal import Decimal

from ledgercore.domain.documents.entities import CreditNote, Invoice, LineItem, Quote
from ledgercore.domain.documents.value_objects import (
    DiscountSpec,
    DiscountType,
    DocumentNumber,
    InvoiceStatus,
    QuoteStatus,
)
from ledgercore.domain.events import EventType, WebhookSubscription
from ledgercore.domain.identity.entities import Role, User
from ledgercore.domain.shared.money import Money
from ledgercore.domain.shared.vat import VatRate
from ledgercore.infrastructure.db.models import (
    CreditNoteLineModel,
    CreditNoteModel,
    InvoiceLineModel,
    InvoiceModel,
    QuoteLineModel,
    QuoteModel,
    UserModel,
    WebhookSubscriptionModel,
)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _discount_spec_from_db(
    type_str: str | None, value: Decimal | None
) -> DiscountSpec | None:
    if type_str is None or value is None:
        return None
    return DiscountSpec(type=DiscountType(type_str), value=value)


def _discount_spec_to_db(spec: DiscountSpec | None) -> tuple[str | None, Decimal | None]:
    if spec is None:
        return None, None
    return spec.type.value, spec.value


def _document_number_from_db(
    prefix: str | None, year: int | None, sequence: int | None
) -> DocumentNumber | None:
    if prefix is None or year is None or sequence is None:
        return None
    return DocumentNumber(prefix=prefix, year=year, sequence=sequence)


def _line_from_db(
    m: InvoiceLineModel | QuoteLineModel | CreditNoteLineModel,
) -> LineItem:
    return LineItem(
        id=m.id,
        description=m.description,
        quantity=m.quantity,
        unit_price=Money(amount=m.unit_price_amount, currency=m.unit_price_currency),
        vat_rate=VatRate[m.vat_rate],  # stored by enum name: STANDARD, REDUCED …
        discount=_discount_spec_from_db(m.discount_type, m.discount_value),
    )


def _apply_line_to_model(
    line: LineItem,
    position: int,
    model: InvoiceLineModel | QuoteLineModel | CreditNoteLineModel,
) -> None:
    disc_type, disc_val = _discount_spec_to_db(line.discount)
    model.id = line.id  # type: ignore[assignment]
    model.position = position
    model.description = line.description
    model.quantity = line.quantity
    model.unit_price_amount = line.unit_price.amount
    model.unit_price_currency = line.unit_price.currency
    model.vat_rate = line.vat_rate.name  # "STANDARD", "REDUCED" …
    model.discount_type = disc_type
    model.discount_value = disc_val


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------


def invoice_orm_to_entity(m: InvoiceModel) -> Invoice:
    return Invoice(
        id=m.id,
        company_id=m.company_id,
        client_id=m.client_id,
        lines=tuple(_line_from_db(line) for line in m.lines),
        issue_date=m.issue_date,
        due_date=m.due_date,
        status=InvoiceStatus(m.status),
        number=_document_number_from_db(m.number_prefix, m.number_year, m.number_sequence),
        global_discount=_discount_spec_from_db(m.global_discount_type, m.global_discount_value),
        notes=m.notes,
    )


def apply_invoice_to_model(entity: Invoice, model: InvoiceModel) -> None:
    """Write all scalar fields of *entity* into *model* (new or existing row)."""
    disc_type, disc_val = _discount_spec_to_db(entity.global_discount)
    number = entity.number
    model.company_id = entity.company_id
    model.client_id = entity.client_id
    model.issue_date = entity.issue_date
    model.due_date = entity.due_date
    model.status = entity.status.value
    model.number_prefix = number.prefix if number else None
    model.number_year = number.year if number else None
    model.number_sequence = number.sequence if number else None
    model.global_discount_type = disc_type
    model.global_discount_value = disc_val
    model.notes = entity.notes
    # Replace lines; cascade="all, delete-orphan" handles deletion of old rows.
    new_lines: list[InvoiceLineModel] = []
    for i, line in enumerate(entity.lines):
        line_model = InvoiceLineModel(invoice_id=entity.id)
        _apply_line_to_model(line, i, line_model)
        new_lines.append(line_model)
    model.lines = new_lines


# ---------------------------------------------------------------------------
# Quote
# ---------------------------------------------------------------------------


def quote_orm_to_entity(m: QuoteModel) -> Quote:
    return Quote(
        id=m.id,
        company_id=m.company_id,
        client_id=m.client_id,
        lines=tuple(_line_from_db(line) for line in m.lines),
        issue_date=m.issue_date,
        valid_until=m.valid_until,
        status=QuoteStatus(m.status),
        number=_document_number_from_db(m.number_prefix, m.number_year, m.number_sequence),
        global_discount=_discount_spec_from_db(m.global_discount_type, m.global_discount_value),
        notes=m.notes,
    )


def apply_quote_to_model(entity: Quote, model: QuoteModel) -> None:
    disc_type, disc_val = _discount_spec_to_db(entity.global_discount)
    number = entity.number
    model.company_id = entity.company_id
    model.client_id = entity.client_id
    model.issue_date = entity.issue_date
    model.valid_until = entity.valid_until
    model.status = entity.status.value
    model.number_prefix = number.prefix if number else None
    model.number_year = number.year if number else None
    model.number_sequence = number.sequence if number else None
    model.global_discount_type = disc_type
    model.global_discount_value = disc_val
    model.notes = entity.notes
    new_lines: list[QuoteLineModel] = []
    for i, line in enumerate(entity.lines):
        line_model = QuoteLineModel(quote_id=entity.id)
        _apply_line_to_model(line, i, line_model)
        new_lines.append(line_model)
    model.lines = new_lines


# ---------------------------------------------------------------------------
# Credit note
# ---------------------------------------------------------------------------


def credit_note_orm_to_entity(m: CreditNoteModel) -> CreditNote:
    return CreditNote(
        id=m.id,
        company_id=m.company_id,
        client_id=m.client_id,
        original_invoice_id=m.original_invoice_id,
        lines=tuple(_line_from_db(line) for line in m.lines),
        issue_date=m.issue_date,
        number=_document_number_from_db(m.number_prefix, m.number_year, m.number_sequence),
        notes=m.notes,
    )


def apply_credit_note_to_model(entity: CreditNote, model: CreditNoteModel) -> None:
    number = entity.number
    model.company_id = entity.company_id
    model.client_id = entity.client_id
    model.original_invoice_id = entity.original_invoice_id
    model.issue_date = entity.issue_date
    model.number_prefix = number.prefix if number else None
    model.number_year = number.year if number else None
    model.number_sequence = number.sequence if number else None
    model.notes = entity.notes
    new_lines: list[CreditNoteLineModel] = []
    for i, line in enumerate(entity.lines):
        line_model = CreditNoteLineModel(credit_note_id=entity.id)
        _apply_line_to_model(line, i, line_model)
        new_lines.append(line_model)
    model.lines = new_lines


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------


def user_orm_to_entity(m: UserModel) -> User:
    return User(
        id=m.id,
        company_id=m.company_id,
        email=m.email,
        role=Role(m.role),
        hashed_password=m.hashed_password,
    )


def apply_user_to_model(entity: User, model: UserModel) -> None:
    model.company_id = entity.company_id
    model.email = entity.email
    model.role = entity.role.value
    model.hashed_password = entity.hashed_password


# ---------------------------------------------------------------------------
# Webhook subscription
# ---------------------------------------------------------------------------


def webhook_orm_to_entity(m: WebhookSubscriptionModel) -> WebhookSubscription:
    return WebhookSubscription(
        id=m.id,
        company_id=m.company_id,
        url=m.url,
        secret=m.secret,
        events=frozenset(EventType(v) for v in m.events),
        is_active=m.is_active,
    )


def apply_webhook_to_model(
    entity: WebhookSubscription, model: WebhookSubscriptionModel
) -> None:
    model.company_id = entity.company_id
    model.url = entity.url
    model.secret = entity.secret
    model.events = [e.value for e in entity.events]
    model.is_active = entity.is_active
