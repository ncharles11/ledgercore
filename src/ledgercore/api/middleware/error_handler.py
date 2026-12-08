"""Map domain errors and application errors to HTTP responses.

The domain must never import FastAPI.  All DomainError / ApplicationError
subclasses bubble up to this layer where they are converted to JSON responses
with the correct status code.  FastAPI's built-in 422 validation handling is
left untouched; only our own exception hierarchy is intercepted here.
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ledgercore.application.errors import (
    ApplicationError,
    InvoiceNotFound,
    QuoteNotConvertible,
    QuoteNotFound,
)
from ledgercore.domain.shared.errors import (
    DomainError,
    IllegalTransition,
    ImmutableDocument,
    InvalidAmount,
    InvalidDiscount,
    NumberingConflict,
    PermissionDenied,
)

# ---------------------------------------------------------------------------
# Status-code mapping
# ---------------------------------------------------------------------------

_DOMAIN_STATUS: dict[type[DomainError], int] = {
    IllegalTransition: 409,
    ImmutableDocument: 409,
    NumberingConflict: 409,
    PermissionDenied: 403,
    InvalidDiscount: 422,
    InvalidAmount: 422,
}

_APP_STATUS: dict[type[ApplicationError], int] = {
    InvoiceNotFound: 404,
    QuoteNotFound: 404,
    QuoteNotConvertible: 409,
}


def _domain_status(exc: DomainError) -> int:
    for cls, code in _DOMAIN_STATUS.items():
        if isinstance(exc, cls):
            return code
    return 500


def _app_status(exc: ApplicationError) -> int:
    for cls, code in _APP_STATUS.items():
        if isinstance(exc, cls):
            return code
    return 500


# ---------------------------------------------------------------------------
# Registration helper
# ---------------------------------------------------------------------------


def register_error_handlers(app: FastAPI) -> None:
    """Attach domain/application exception handlers to *app*."""

    @app.exception_handler(DomainError)
    async def handle_domain_error(
        request: Request, exc: DomainError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=_domain_status(exc),
            content={"detail": str(exc)},
        )

    @app.exception_handler(ApplicationError)
    async def handle_application_error(
        request: Request, exc: ApplicationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=_app_status(exc),
            content={"detail": str(exc)},
        )
