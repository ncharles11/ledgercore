from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+asyncpg://ledgercore:ledgercore@localhost:5432/ledgercore"
    )
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "changeme-in-production"
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "noreply@example.com"

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg_driver(cls, value: str) -> str:
        """Accept plain PostgreSQL URIs, such as the ``uri`` key of the Secret
        CloudNativePG generates, and select the asyncpg driver."""
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value[len(prefix):]
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
