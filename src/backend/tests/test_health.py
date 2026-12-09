"""API-REQ-29: ``GET /health`` повертає 200 або 503 (SRS-NFR-REL-01)."""

import asyncio

from tests.conftest import ClientFactory, failing_probe, ok_probe


def test_health_ok_when_all_dependencies_available(make_client: ClientFactory) -> None:
    response = make_client().get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_503_names_failed_dependency(make_client: ClientFactory) -> None:
    client = make_client({"postgres": ok_probe, "redis": failing_probe})

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == 503
    assert body["detail"] == "Unavailable: redis"


def test_health_503_when_dependency_hangs(make_client: ClientFactory) -> None:
    async def hanging_probe() -> None:
        await asyncio.sleep(10)

    client = make_client({"postgres": hanging_probe})

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "Unavailable: postgres"
