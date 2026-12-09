"""Підключення до PostgreSQL і Redis та перевірки їх стану."""

from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

Probe = Callable[[], Awaitable[None]]
"""Перевірка залежності: завершується без винятку, якщо залежність доступна."""


def create_engine(database_url: str, pool_size: int) -> AsyncEngine:
    return create_async_engine(database_url, pool_size=pool_size, pool_pre_ping=True)


def create_redis(redis_url: str) -> "Redis":
    return Redis.from_url(redis_url)


def postgres_probe(engine: AsyncEngine) -> Probe:
    async def probe() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    return probe


def redis_probe(client: "Redis") -> Probe:
    async def probe() -> None:
        await client.ping()

    return probe
