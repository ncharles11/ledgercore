"""FastAPI dependency functions shared by all routers.

Dependency graph (simplified):
  get_session → get_current_user → require_roles(...)
                                → get_current_company_id
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ledgercore.config import get_settings
from ledgercore.domain.identity.entities import Role, User
from ledgercore.infrastructure.db.repositories import SqlAlchemyUserRepo
from ledgercore.infrastructure.db.session import get_session_factory

_ACCESS_TOKEN_EXPIRE_SECONDS = 15 * 60   # 15 minutes
_REFRESH_TOKEN_EXPIRE_SECONDS = 7 * 24 * 3600  # 7 days
_ALGORITHM = "HS256"

bearer_scheme = HTTPBearer(auto_error=True)


# ---------------------------------------------------------------------------
# Database session
# ---------------------------------------------------------------------------


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield one async session per request; closed on response completion."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------


def create_access_token(user: User) -> str:
    import datetime

    now = datetime.datetime.now(datetime.UTC)
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "company_id": str(user.company_id),
        "role": user.role.value,
        "iat": now,
        "exp": now + datetime.timedelta(seconds=_ACCESS_TOKEN_EXPIRE_SECONDS),
        "type": "access",
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm=_ALGORITHM)


def create_refresh_token(user: User) -> str:
    import datetime

    now = datetime.datetime.now(datetime.UTC)
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "iat": now,
        "exp": now + datetime.timedelta(seconds=_REFRESH_TOKEN_EXPIRE_SECONDS),
        "type": "refresh",
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm=_ALGORITHM)


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    """Decode and validate a JWT.  Raises ``HTTPException`` on any failure."""
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            get_settings().secret_key,
            algorithms=[_ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token") from None

    if payload.get("type") != expected_type:
        raise HTTPException(status_code=401, detail="Invalid token type")
    return payload


# ---------------------------------------------------------------------------
# Current user
# ---------------------------------------------------------------------------


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    payload = decode_token(credentials.credentials, "access")
    user_id = uuid.UUID(payload["sub"])
    repo = SqlAlchemyUserRepo(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# ---------------------------------------------------------------------------
# RBAC guards (return the verified User so routes can access company_id/role)
# ---------------------------------------------------------------------------


def require_roles(*roles: Role) -> Callable[..., Any]:
    """Return a FastAPI dependency that enforces one of the given roles."""

    async def _guard(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return _guard


require_owner_or_manager = require_roles(Role.OWNER, Role.MANAGER)
require_any_authenticated = require_roles(Role.OWNER, Role.MANAGER, Role.CLIENT)
