"""Підключення до PostgreSQL і Redis та перевірки їх стану."""

from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

Probe = Callable[[], Awaitable[None]]
"""Перевірка залежності: завершується без винятку, якщо залежність доступна."""


DB_CONNECT_TIMEOUT_S = 2.0
DB_COMMAND_TIMEOUT_S = 3.0
"""Більше за ``statement_timeout`` (2 с): спрацьовує, лише якщо сервер БД не відповідає."""
DB_POOL_TIMEOUT_S = 5.0
REDIS_TIMEOUT_S = 0.5


def create_engine(database_url: str, pool_size: int) -> AsyncEngine:
    """Тайм-аути обов’язкові: без них запити до завислої бази чекали б безкінечно."""
    return create_async_engine(
        database_url,
        pool_size=pool_size,
        pool_pre_ping=True,
        pool_timeout=DB_POOL_TIMEOUT_S,
        connect_args={"timeout": DB_CONNECT_TIMEOUT_S, "command_timeout": DB_COMMAND_TIMEOUT_S},
    )


def create_redis(redis_url: str) -> "Redis":
    # Одна повторна спроба потрібна після перезапуску Redis: з’єднання в пулі вже розірвані.
    return Redis.from_url(
        redis_url,
        socket_timeout=REDIS_TIMEOUT_S,
        socket_connect_timeout=REDIS_TIMEOUT_S,
        retry=Retry(NoBackoff(), retries=1),
    )


def postgres_probe(engine: AsyncEngine) -> Probe:
    async def probe() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    return probe


def redis_probe(client: "Redis") -> Probe:
    async def probe() -> None:
        await client.ping()

    return probe
