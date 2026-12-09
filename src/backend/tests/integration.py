"""Спільне для інтеграційних тестів: справжні PostgreSQL і Redis.

Тести виконуються, якщо задано BABELSHELF_TEST_DATABASE_URL і
BABELSHELF_TEST_REDIS_URL (у CI — сервіси workflow; локально — docker compose:
``postgresql+asyncpg://babelshelf:babelshelf@127.0.0.1:5433/babelshelf_test`` і
``redis://127.0.0.1:6379/15``).
"""

import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ.get("BABELSHELF_TEST_DATABASE_URL")
REDIS_URL = os.environ.get("BABELSHELF_TEST_REDIS_URL")

requires_infrastructure = pytest.mark.skipif(
    DATABASE_URL is None or REDIS_URL is None,
    reason="BABELSHELF_TEST_DATABASE_URL and BABELSHELF_TEST_REDIS_URL are not set",
)


def upgrade_database(url: str) -> None:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")


async def _execute(url: str, sql: str) -> list[tuple[object, ...]]:
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        result = await conn.execute(text(sql))
        rows = [tuple(row) for row in result] if result.returns_rows else []
    await engine.dispose()
    return rows


def execute_sql(url: str, sql: str) -> list[tuple[object, ...]]:
    """Виконати SQL у тесті (окремий цикл подій, окреме з’єднання)."""
    return asyncio.run(_execute(url, sql))
