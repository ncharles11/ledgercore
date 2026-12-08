"""Authentication routes: register, login, token refresh.

Security model (architecture §3):
  - Access token: short-lived JWT (15 min) returned in the response body.
  - Refresh token: long-lived JWT (7 days) set as an HttpOnly, Secure,
    SameSite=Strict cookie scoped to the /api/v1/auth/refresh path.
"""
from __future__ import annotations

import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.api.deps import (
    _REFRESH_TOKEN_EXPIRE_SECONDS,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_session,
)
from ledgercore.api.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from ledgercore.domain.identity.entities import Role, User
from ledgercore.infrastructure.db.repositories import SqlAlchemyUserRepo

router = APIRouter(prefix="/auth", tags=["auth"])

_ph = PasswordHasher()
_ACCESS_EXPIRE = 15 * 60  # seconds


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(
    body: RegisterRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    """Create a new company + owner account.

    Each registration provisions a fresh ``company_id`` UUID.  The user
    always receives the ``OWNER`` role — managers and clients are invited
    separately (future milestone).
    """
    repo = SqlAlchemyUserRepo(session)
    existing = await repo.get_by_email(body.email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        email=body.email,
        role=Role.OWNER,
        hashed_password=_ph.hash(body.password),
    )
    await repo.save(user)
    await session.commit()

    _set_refresh_cookie(response, create_refresh_token(user))
    return TokenResponse(
        access_token=create_access_token(user),
        expires_in=_ACCESS_EXPIRE,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    repo = SqlAlchemyUserRepo(session)
    user = await repo.get_by_email(body.email)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    try:
        _ph.verify(user.hashed_password, body.password)
    except VerifyMismatchError:
        raise HTTPException(status_code=401, detail="Invalid credentials") from None

    if _ph.check_needs_rehash(user.hashed_password):
        import dataclasses

        user = dataclasses.replace(user, hashed_password=_ph.hash(body.password))
        await repo.save(user)
        await session.commit()

    _set_refresh_cookie(response, create_refresh_token(user))
    return TokenResponse(
        access_token=create_access_token(user),
        expires_in=_ACCESS_EXPIRE,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    if refresh_token is None:
        raise HTTPException(status_code=401, detail="No refresh token")

    payload = decode_token(refresh_token, "refresh")
    user_id = uuid.UUID(payload["sub"])

    repo = SqlAlchemyUserRepo(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")

    _set_refresh_cookie(response, create_refresh_token(user))
    return TokenResponse(
        access_token=create_access_token(user),
        expires_in=_ACCESS_EXPIRE,
    )


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key="refresh_token",
        value=token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=_REFRESH_TOKEN_EXPIRE_SECONDS,
        path="/api/v1/auth/refresh",
    )
