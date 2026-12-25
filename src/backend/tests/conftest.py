from collections.abc import Iterator
from typing import Protocol

import pytest
from fastapi.testclient import TestClient

from babelshelf.config import Settings
from babelshelf.main import create_app
from babelshelf.shared.infrastructure import Probe
from tests.contract import check_response


async def ok_probe() -> None:
    return None


async def failing_probe() -> None:
    raise ConnectionError("dependency is down")


class ClientFactory(Protocol):
    def __call__(self, probes: dict[str, Probe] | None = None) -> TestClient: ...


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test", health_probe_timeout_s=0.5)


@pytest.fixture
def make_client(settings: Settings) -> Iterator[ClientFactory]:
    """Клієнт із підміненими перевірками залежностей (без PostgreSQL і Redis)."""
    clients: list[TestClient] = []

    def factory(probes: dict[str, Probe] | None = None) -> TestClient:
        app = create_app(settings, probes or {"postgres": ok_probe, "redis": ok_probe})
        client = TestClient(app, raise_server_exceptions=False)
        client.__enter__()
        clients.append(client)
        return client

    yield factory
    for client in clients:
        client.__exit__(None, None, None)


# --- Інтеграційні фікстури: справжні PostgreSQL і Redis ----------------------------------


@pytest.fixture(scope="session")
def migrated_database() -> str:
    from tests.integration import DATABASE_URL, upgrade_database

    if DATABASE_URL is None:
        pytest.skip("BABELSHELF_TEST_DATABASE_URL is not set")
    upgrade_database(DATABASE_URL)
    return DATABASE_URL


@pytest.fixture
def api(migrated_database: str) -> Iterator[TestClient]:
    """Застосунок з реальними залежностями і чистим станом для кожного тесту.

    base_url з https: cookie refresh_token має атрибут Secure, і клієнт тестів,
    як і браузер, не надсилає такі cookie через http на інші хости, крім localhost.
    """
    from redis import Redis

    from tests.integration import REDIS_URL, execute_sql

    if REDIS_URL is None:
        pytest.skip("BABELSHELF_TEST_REDIS_URL is not set")
    execute_sql(
        migrated_database,
        "TRUNCATE identity.auth_events, identity.refresh_tokens, identity.users, "
        "catalog.edition_genres, catalog.editions, "
        "library.library_entries, reading.reading_sessions, messaging.outbox_events "
        "RESTART IDENTITY CASCADE",
    )
    Redis.from_url(REDIS_URL).flushdb()

    app_settings = Settings(environment="test", database_url=migrated_database, redis_url=REDIS_URL)
    with TestClient(create_app(app_settings), base_url="https://testserver") as client:
        client.event_hooks = {"response": [check_response]}
        yield client
