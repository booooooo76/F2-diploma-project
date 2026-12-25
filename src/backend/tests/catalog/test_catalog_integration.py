"""catalog на справжніх PostgreSQL і Redis: запобіжник, власний каталог, /editions.

Зовнішні API (Google Books, Open Library) підмінено тестовими джерелами:
CI не повинен залежати від інтернету й чужих квот.
"""

import asyncio
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import replace
from typing import Any, TypeVar

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from babelshelf.modules.catalog.adapters.redis import RedisCircuitBreaker, RedisSearchCache
from babelshelf.modules.catalog.adapters.sql import SqlEditionRepository
from babelshelf.modules.catalog.application.search import CatalogService
from babelshelf.modules.catalog.composition import CatalogModule
from babelshelf.modules.catalog.domain.model import EditionSource
from babelshelf.shared.database import ModuleDatabase
from tests.catalog.fakes import FakeSource, candidate, down
from tests.integration import DATABASE_URL, REDIS_URL, requires_infrastructure

pytestmark = requires_infrastructure

T = TypeVar("T")


def run(factory: Callable[[], Coroutine[Any, Any, T]]) -> T:
    return asyncio.run(factory())


# --- Circuit Breaker у Redis -------------------------------------------------------------


@pytest.fixture
def breaker_redis() -> str:
    assert REDIS_URL is not None
    from redis import Redis as SyncRedis

    SyncRedis.from_url(REDIS_URL).flushdb()
    return REDIS_URL


def test_srs_nfr_rel_04_breaker_opens_at_half_failures_of_10_calls(breaker_redis: str) -> None:
    async def scenario() -> list[str]:
        redis = Redis.from_url(breaker_redis)
        breaker = RedisCircuitBreaker(redis, "test")
        states = []
        for _ in range(5):
            await breaker.record_success()
        for _ in range(4):
            await breaker.record_failure()
        states.append(await breaker.state())  # 9 викликів — замало для рішення
        await breaker.record_failure()
        states.append(await breaker.state())  # 10 викликів, 50 % помилок
        await redis.aclose()
        return states

    assert run(scenario) == ["closed", "open"]


def test_half_open_breaker_closes_on_success_and_reopens_on_failure(breaker_redis: str) -> None:
    async def scenario() -> list[str]:
        redis = Redis.from_url(breaker_redis)
        breaker = RedisCircuitBreaker(redis, "test")
        for _ in range(10):
            await breaker.record_failure()
        await redis.delete("catalog:breaker:test:open")  # «минуло 30 с»
        states = [await breaker.state()]
        await breaker.record_failure()  # пробний запит невдалий
        states.append(await breaker.state())
        await redis.delete("catalog:breaker:test:open")
        await breaker.record_success()  # пробний запит успішний
        states.append(await breaker.state())
        await redis.aclose()
        return states

    assert run(scenario) == ["half_open", "open", "closed"]


# --- /editions через API -----------------------------------------------------------------


def _install_catalog(api: TestClient, primary: FakeSource, fallback: FakeSource) -> None:
    """Підмінити джерела в уже запущеному застосунку; Redis і PostgreSQL — справжні."""
    assert DATABASE_URL is not None and REDIS_URL is not None
    app: Any = api.app
    real: CatalogModule = app.state.catalog

    async def no_sleep(_: float) -> None:
        return None

    service = CatalogService(
        primary=primary,
        fallback=fallback,
        breaker=RedisCircuitBreaker(app.state.redis, "google_books"),
        cache=RedisSearchCache(app.state.redis),
        editions=SqlEditionRepository(ModuleDatabase(app.state.engine, "catalog")),
        sleep=no_sleep,
    )
    app.state.catalog = CatalogModule(service=service, http=real.http)


def _token(api: TestClient) -> dict[str, str]:
    body = {"email": "reader@example.com", "password": "корінці на полиці 2026"}
    api.post("/api/v1/auth/register", json={**body, "privacyNoticeAccepted": True})
    token = api.post("/api/v1/auth/login", json=body).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def test_srs_fun_07_search_returns_editions_with_ids_and_genres(api: TestClient) -> None:
    _install_catalog(
        api, FakeSource("google", [candidate(isbn13="9780306406157")]), FakeSource("ol")
    )
    headers = _token(api)

    response = api.get("/api/v1/editions", params={"q": "тіні"}, headers=headers)

    assert response.status_code == 200
    [item] = response.json()["items"]
    assert uuid.UUID(item["id"])
    assert item["isbn13"] == "9780306406157"
    assert item["pageCount"] == 120
    assert item["genres"] == ["Художня проза"]
    again = api.get(f"/api/v1/editions/{item['id']}", headers=headers)
    assert again.status_code == 200
    assert again.json()["genres"] == ["Художня проза"]


def test_same_isbn_from_fallback_source_reuses_existing_edition(api: TestClient) -> None:
    google_hit = candidate("g1", isbn13="9780306406157")
    ol_hit = candidate("OL1W", source=EditionSource.OPEN_LIBRARY, isbn13="9780306406157")
    _install_catalog(
        api, FakeSource("google", [google_hit], down(), down(), down()), FakeSource("ol", [ol_hit])
    )
    headers = _token(api)

    first = api.get("/api/v1/editions", params={"q": "перший"}, headers=headers).json()
    second = api.get("/api/v1/editions", params={"q": "другий"}, headers=headers).json()

    assert first["items"][0]["id"] == second["items"][0]["id"]


def test_srs_fun_14_isbn_lookup_returns_the_edition(api: TestClient) -> None:
    _install_catalog(
        api, FakeSource("google", [candidate(isbn13="9780306406157")]), FakeSource("ol")
    )

    response = api.get("/api/v1/editions", params={"isbn": "9780306406157"}, headers=_token(api))

    assert response.status_code == 200
    assert [e["isbn13"] for e in response.json()["items"]] == ["9780306406157"]


def test_google_books_metadata_replaces_open_library_and_search_shows_stored_data(
    api: TestClient,
) -> None:
    work = replace(
        candidate("OL1W", source=EditionSource.OPEN_LIBRARY, isbn13="9780306406157"),
        title="The Last Wish",
    )
    edition = replace(candidate("g1", isbn13="9780306406157"), title="Останнє бажання")
    _install_catalog(
        api, FakeSource("google", down(), down(), down(), [edition]), FakeSource("ol", [work])
    )
    headers = _token(api)

    first = api.get("/api/v1/editions", params={"q": "перший"}, headers=headers).json()["items"][0]
    second = api.get("/api/v1/editions", params={"q": "другий"}, headers=headers).json()["items"][0]
    stored = api.get(f"/api/v1/editions/{first['id']}", headers=headers).json()

    assert first["title"] == "The Last Wish"
    assert second["id"] == first["id"]
    assert stored == second
    assert stored["title"] == "Останнє бажання"


def test_parallel_searches_save_same_editions_without_deadlock(migrated_database: str) -> None:
    tag = uuid.uuid4().hex[:8]
    found = [candidate(f"{tag}-{i}") for i in range(20)]

    async def scenario() -> list[int]:
        engine = create_async_engine(migrated_database, pool_size=6)
        repository = SqlEditionRepository(ModuleDatabase(engine, "catalog"))
        orders = [found, found[::-1], found[10:] + found[:10], found[::2] + found[1::2]]
        saved = await asyncio.gather(*(repository.upsert(order) for order in orders))
        await engine.dispose()
        return [len(editions) for editions in saved]

    assert run(scenario) == [20, 20, 20, 20]


def test_search_requires_token_and_exactly_one_query_parameter(api: TestClient) -> None:
    _install_catalog(api, FakeSource("google"), FakeSource("ol"))
    headers = _token(api)

    assert api.get("/api/v1/editions", params={"q": "тіні"}).status_code == 401
    assert api.get("/api/v1/editions", headers=headers).status_code == 422
    both = {"q": "тіні", "isbn": "9780306406157"}
    assert api.get("/api/v1/editions", params=both, headers=headers).status_code == 422
    bad_check_digit = {"isbn": "9780306406158"}
    assert api.get("/api/v1/editions", params=bad_check_digit, headers=headers).status_code == 422


def test_both_sources_down_returns_503_with_retry_after(api: TestClient) -> None:
    _install_catalog(api, FakeSource("google", down(), down(), down()), FakeSource("ol", down()))

    response = api.get("/api/v1/editions", params={"q": "тіні"}, headers=_token(api))

    assert response.status_code == 503
    assert response.headers["retry-after"] == "30"


def test_unknown_edition_is_404(api: TestClient) -> None:
    _install_catalog(api, FakeSource("google"), FakeSource("ol"))

    response = api.get(f"/api/v1/editions/{uuid.uuid4()}", headers=_token(api))

    assert response.status_code == 404


def test_engine_is_reachable_for_direct_repository_use() -> None:
    """Санітарна перевірка: репозиторій працює і поза застосунком (знадобиться scanner)."""
    assert DATABASE_URL is not None

    async def scenario() -> int:
        engine = create_async_engine(DATABASE_URL)
        repository = SqlEditionRepository(ModuleDatabase(engine, "catalog"))
        found = await repository.get_many([uuid.uuid4()])
        await engine.dispose()
        return len(found)

    assert run(scenario) == 0
