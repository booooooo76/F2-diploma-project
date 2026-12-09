from collections.abc import Iterator
from typing import Protocol

import pytest
from fastapi.testclient import TestClient

from babelshelf.config import Settings
from babelshelf.main import create_app
from babelshelf.shared.infrastructure import Probe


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
