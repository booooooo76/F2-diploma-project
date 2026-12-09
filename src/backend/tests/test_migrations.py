"""Міграції застосовуються до чистої бази і відкочуються без залишків.

Потрібен PostgreSQL: тест виконується, якщо задано BABELSHELF_TEST_DATABASE_URL
(у CI — сервіс postgres; локально — ``docker compose up -d postgres``, порт 5433).
"""

import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from babelshelf.modules import MODULE_SCHEMAS

DATABASE_URL = os.environ.get("BABELSHELF_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    DATABASE_URL is None, reason="BABELSHELF_TEST_DATABASE_URL is not set"
)


def _alembic_config(url: str) -> Config:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return config


async def _schemas(url: str) -> set[str]:
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        rows = await connection.execute(text("SELECT schema_name FROM information_schema.schemata"))
        names = {row[0] for row in rows}
    await engine.dispose()
    return names


def test_upgrade_creates_module_schemas_and_downgrade_removes_them() -> None:
    assert DATABASE_URL is not None
    config = _alembic_config(DATABASE_URL)
    expected = {*MODULE_SCHEMAS, "messaging"}

    command.upgrade(config, "head")
    assert expected <= asyncio.run(_schemas(DATABASE_URL))

    command.downgrade(config, "base")
    assert not expected & asyncio.run(_schemas(DATABASE_URL))

    command.upgrade(config, "head")
