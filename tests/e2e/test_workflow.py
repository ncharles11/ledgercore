"""End-to-end workflow tests via HTTP.

Tests the full stack: HTTP → FastAPI router → use case → SQLite ORM → response.
Authentication (JWT), RBAC, schema validation, and error mapping are all
exercised without mocking the HTTP layer.
"""
from __future__ import annotations

import datetime

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.e2e

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REGISTER_URL = "/api/v1/auth/register"
_LOGIN_URL = "/api/v1/auth/login"
_REFRESH_URL = "/api/v1/auth/refresh"
_INVOICES_URL = "/api/v1/invoices"

_VALID_REGISTRATION = {
    "email": "owner@example.com",
    "password": "strongpass1",
}

_LINE = {
    "description": "Consulting",
    "quantity": "2",
    "unit_price": "500.00",
    "vat_rate": "STANDARD",
    "currency": "EUR",
}


def _invoice_payload(**kwargs: object) -> dict:
    return {
        "client_id": "00000000-0000-0000-0000-000000000001",
        "issue_date": str(datetime.date.today()),
        "due_date": str(datetime.date.today() + datetime.timedelta(days=30)),
        "lines": [_LINE],
        **kwargs,
    }


async def _register_and_login(client: AsyncClient) -> str:
    """Register a user and return the access token."""
    r = await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


async def test_register_returns_access_token(client: AsyncClient) -> None:
    r = await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 201
    body = r.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60


async def test_register_sets_refresh_cookie(client: AsyncClient) -> None:
    r = await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 201
    assert "refresh_token" in r.cookies


async def test_register_duplicate_email_returns_409(client: AsyncClient) -> None:
    await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    r = await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 409


async def test_register_short_password_returns_422(client: AsyncClient) -> None:
    r = await client.post(
        _REGISTER_URL, json={"email": "x@example.com", "password": "short"}
    )
    assert r.status_code == 422


async def test_login_returns_access_token(client: AsyncClient) -> None:
    await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    r = await client.post(_LOGIN_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 200
    assert "access_token" in r.json()


async def test_login_sets_refresh_cookie(client: AsyncClient) -> None:
    await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    r = await client.post(_LOGIN_URL, json=_VALID_REGISTRATION)
    assert r.status_code == 200
    assert "refresh_token" in r.cookies


async def test_login_wrong_password_returns_401(client: AsyncClient) -> None:
    await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    r = await client.post(
        _LOGIN_URL, json={**_VALID_REGISTRATION, "password": "wrongpassword"}
    )
    assert r.status_code == 401


async def test_login_unknown_email_returns_401(client: AsyncClient) -> None:
    r = await client.post(
        _LOGIN_URL, json={"email": "ghost@example.com", "password": "somepass1"}
    )
    assert r.status_code == 401


async def test_refresh_returns_new_access_token(client: AsyncClient) -> None:
    await client.post(_REGISTER_URL, json=_VALID_REGISTRATION)
    login = await client.post(_LOGIN_URL, json=_VALID_REGISTRATION)
    # Cookie is Secure; httpx won't forward it over http:// — send it manually.
    token_value = login.cookies["refresh_token"]
    r = await client.post(_REFRESH_URL, headers={"Cookie": f"refresh_token={token_value}"})
    assert r.status_code == 200
    assert "access_token" in r.json()


async def test_refresh_without_cookie_returns_401(client: AsyncClient) -> None:
    r = await client.post(_REFRESH_URL)
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------


async def test_security_headers_present(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    r = await client.get(
        _INVOICES_URL, headers={"Authorization": f"Bearer {token}"}
    )
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"


# ---------------------------------------------------------------------------
# Invoice CRUD
# ---------------------------------------------------------------------------


async def test_create_invoice_returns_201(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "draft"
    assert body["number"] is None
    assert len(body["lines"]) == 1
    assert "totals" in body


async def test_create_invoice_computes_correct_totals(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 201
    totals = r.json()["totals"]
    # 2 × 500 HT = 1000 HT, 20 % VAT → 200 VAT, 1200 TTC
    assert totals["net_ht"]["amount"] == "1000.00"
    assert totals["total_vat"]["amount"] == "200.00"
    assert totals["total_ttc"]["amount"] == "1200.00"


async def test_get_invoice_returns_200(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    create_r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    invoice_id = create_r.json()["id"]
    r = await client.get(
        f"{_INVOICES_URL}/{invoice_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    assert r.json()["id"] == invoice_id


async def test_list_invoices_returns_created_invoice(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    r = await client.get(_INVOICES_URL, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert len(r.json()) == 1


async def test_create_invoice_without_auth_returns_403(client: AsyncClient) -> None:
    r = await client.post(_INVOICES_URL, json=_invoice_payload())
    assert r.status_code in (401, 403)


async def test_create_invoice_empty_lines_returns_422(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    r = await client.post(
        _INVOICES_URL,
        json={**_invoice_payload(), "lines": []},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Full workflow: create → validate
# ---------------------------------------------------------------------------


async def test_validate_invoice_assigns_number(client: AsyncClient) -> None:
    token = await _register_and_login(client)

    # Step 1: create draft invoice
    create_r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create_r.status_code == 201
    invoice_id = create_r.json()["id"]

    # Step 2: validate → assigns sequential number, triggers background tasks
    validate_r = await client.post(
        f"{_INVOICES_URL}/{invoice_id}/validate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert validate_r.status_code == 200
    body = validate_r.json()
    assert body["status"] == "sent"
    # Number format: INV-{year}-0001
    assert body["number"].startswith("INV-")
    assert body["number"].endswith("-0001")


async def test_validate_same_invoice_twice_returns_409(client: AsyncClient) -> None:
    """Second validation attempt must be rejected (ImmutableDocument → 409)."""
    token = await _register_and_login(client)
    create_r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    invoice_id = create_r.json()["id"]
    hdrs = {"Authorization": f"Bearer {token}"}
    first = await client.post(f"{_INVOICES_URL}/{invoice_id}/validate", headers=hdrs)
    assert first.status_code == 200
    second = await client.post(f"{_INVOICES_URL}/{invoice_id}/validate", headers=hdrs)
    assert second.status_code == 409


async def test_validate_nonexistent_invoice_returns_404(client: AsyncClient) -> None:
    token = await _register_and_login(client)
    r = await client.post(
        f"{_INVOICES_URL}/00000000-dead-beef-0000-000000000000/validate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


async def test_validated_invoice_has_number_in_detail(client: AsyncClient) -> None:
    """After validation, GET /invoices/{id} must show the assigned number."""
    token = await _register_and_login(client)
    create_r = await client.post(
        _INVOICES_URL,
        json=_invoice_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    invoice_id = create_r.json()["id"]
    hdrs = {"Authorization": f"Bearer {token}"}
    await client.post(f"{_INVOICES_URL}/{invoice_id}/validate", headers=hdrs)
    detail_r = await client.get(f"{_INVOICES_URL}/{invoice_id}", headers=hdrs)
    assert detail_r.status_code == 200
    body = detail_r.json()
    assert body["status"] == "sent"
    assert body["number"] is not None
    assert body["number"].startswith("INV-")
