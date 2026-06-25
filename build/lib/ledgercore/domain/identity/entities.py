from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import Enum


class Role(Enum):
    """RBAC roles (requirements §2.1).

    Permission enforcement is applied at the FastAPI dependency level (router);
    the role is carried in the access token and passed as actor context.
    """

    OWNER = "owner"      # Administrator: full access including billing and members
    MANAGER = "manager"  # Can create / modify draft documents; no critical settings
    CLIENT = "client"    # Read-only external viewer: own documents only


@dataclass(frozen=True)
class User:
    """Minimal user entity — extended in domain/identity/ in a later milestone."""

    id: uuid.UUID
    company_id: uuid.UUID
    email: str
    role: Role
    hashed_password: str
