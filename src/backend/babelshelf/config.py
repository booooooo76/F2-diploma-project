"""Конфігурація процесу зі змінних середовища з префіксом ``BABELSHELF_``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BABELSHELF_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    database_url: str = "postgresql+asyncpg://babelshelf:babelshelf@localhost:5432/babelshelf"
    redis_url: str = "redis://localhost:6379/0"
    db_pool_size: int = Field(default=10, ge=1, le=50)
    health_probe_timeout_s: float = Field(default=2.0, gt=0, le=10)
    api_prefix: str = "/api/v1"
    jwt_private_key_file: Path | None = None
    """PEM-файл закритого ключа EC P-256 (Docker secret). Без нього — тимчасовий ключ,
    що дозволено лише поза production."""
    compromised_passwords_file: Path | None = None
    google_books_api_key: SecretStr | None = None
    """Необов’язковий ключ Google Books API: без нього діє менша спільна квота."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
