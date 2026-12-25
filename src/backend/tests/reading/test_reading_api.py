"""Сесії читання і статистика на справжніх PostgreSQL і Redis."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from babelshelf.shared.database import ModuleDatabase
from tests.integration import DATABASE_URL, execute_sql, requires_infrastructure
from tests.library.test_library_api import (
    Headers,
    add,
    change,
    in_database,
    outbox,
    seed_edition,
    sign_in,
)

pytestmark = requires_infrastructure

KYIV = ZoneInfo("Europe/Kyiv")


def today() -> date:
    return datetime.now(KYIV).date()


def log(
    api: TestClient,
    user: Headers,
    entry: dict[str, Any],
    pages: tuple[int, int] = (1, 20),
    day: date | None = None,
    minutes: int = 30,
    key: str | None = None,
) -> Any:
    return api.post(
        "/api/v1/reading-sessions",
        json={
            "libraryEntryId": entry["id"],
            "sessionDate": (day or today()).isoformat(),
            "durationMin": minutes,
            "pageFrom": pages[0],
            "pageTo": pages[1],
        },
        headers={**user, "Idempotency-Key": key or str(uuid.uuid4())},
    )


def stats(api: TestClient, user: Headers, period: str, day: date | None = None) -> dict[str, Any]:
    params = {"period": period} | ({"date": day.isoformat()} if day else {})
    response = api.get("/api/v1/stats", params=params, headers=user)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def sql(statement: str) -> list[tuple[object, ...]]:
    assert DATABASE_URL is not None
    return execute_sql(DATABASE_URL, statement)


def session_count() -> object:
    return sql("SELECT count(*) FROM reading.reading_sessions")[0][0]


def new_entry(api: TestClient, user: Headers, status: str = "reading") -> dict[str, Any]:
    entry: dict[str, Any] = add(api, user, seed_edition(), status).json()
    return entry


# --- SRS-FUN-15: сесія читання -----------------------------------------------------------


def test_srs_fun_15_session_is_saved_with_event(api: TestClient) -> None:
    user = sign_in(api)
    entry = new_entry(api, user)
    yesterday = today() - timedelta(days=1)

    response = log(api, user, entry, pages=(10, 35), day=yesterday, minutes=45)

    assert response.status_code == 201
    body = response.json()
    assert (body["pageFrom"], body["pageTo"], body["durationMin"]) == (10, 35, 45)
    event_type, payload = outbox()[-1]
    assert event_type == "reading_session_logged"
    assert payload == {
        "session_id": body["id"],
        "library_entry_id": entry["id"],
        "edition_id": entry["edition"]["id"],
        "pages": 26,
        "duration_min": 45,
        "genre_ids": payload["genre_ids"],
        "local_date": yesterday.isoformat(),  # день читання, а не день внесення
        "timezone": "Europe/Kyiv",
    }
    assert len(payload["genre_ids"]) == 1


def test_first_session_moves_planned_book_to_reading(api: TestClient) -> None:
    user = sign_in(api)
    entry = new_entry(api, user, "planned")

    assert log(api, user, entry).status_code == 201
    assert log(api, user, entry).status_code == 201

    [stored] = api.get("/api/v1/library", headers=user).json()["items"]
    assert (stored["status"], stored["version"]) == ("reading", 2)
    assert [event_type for event_type, _ in outbox()] == [
        "library_entry_added",
        "library_entry_status_changed",
        "reading_session_logged",
        "reading_session_logged",
    ]


def test_parallel_first_sessions_change_status_once(api: TestClient) -> None:
    user = sign_in(api)
    entry = new_entry(api, user, "planned")

    with ThreadPoolExecutor(5) as pool:
        responses = list(pool.map(lambda _: log(api, user, entry), range(5)))

    assert [r.status_code for r in responses] == [201] * 5
    events = [event_type for event_type, _ in outbox()]
    assert events.count("library_entry_status_changed") == 1
    assert events.count("reading_session_logged") == 5


def test_failed_status_change_saves_neither_session_nor_event(api: TestClient) -> None:
    user = sign_in(api)
    entry = new_entry(api, user, "planned")
    sql("REVOKE UPDATE ON library.library_entries FROM babelshelf_library")
    try:
        client = TestClient(api.app, base_url="https://testserver", raise_server_exceptions=False)
        assert log(client, user, entry).status_code == 500
    finally:
        sql("GRANT UPDATE ON library.library_entries TO babelshelf_library")

    assert session_count() == 0
    assert [event_type for event_type, _ in outbox()] == ["library_entry_added"]
    # Ключ і з’єднання після збою придатні: наступна спроба вдається.
    assert log(api, user, entry).status_code == 201


@pytest.mark.parametrize("status", ["finished", "abandoned"])
def test_session_for_finished_or_abandoned_book_is_conflict(api: TestClient, status: str) -> None:
    user = sign_in(api)

    assert log(api, user, new_entry(api, user, status)).status_code == 409
    assert session_count() == 0


@pytest.mark.parametrize(
    ("change_request", "field"),
    [
        ({"pages": (20, 19)}, "body.pageTo"),
        ({"pages": (1, 181)}, "body.pageTo"),
        ({"pages": (0, 5)}, "body.pageFrom"),
        ({"minutes": 1441}, "body.durationMin"),
        ({"day": date(2999, 1, 1)}, "body.sessionDate"),
        ({"day": date(2020, 1, 1)}, "body.sessionDate"),
    ],
)
def test_invalid_session_names_the_field(
    api: TestClient, change_request: dict[str, Any], field: str
) -> None:
    user = sign_in(api)

    response = log(api, user, new_entry(api, user), **change_request)

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == field
    assert session_count() == 0


def test_foreign_entry_is_404_for_sessions(api: TestClient) -> None:
    owner, stranger = sign_in(api), sign_in(api, "other@example.com")
    entry = new_entry(api, owner)

    assert log(api, stranger, entry).status_code == 404
    assert log(api, owner, {"id": str(uuid.uuid4())}).status_code == 404


# --- SRS-NFR-REL-03: повтор запиту -------------------------------------------------------


def test_srs_nfr_rel_03_repeat_is_not_counted_twice_even_without_redis_record(
    api: TestClient,
) -> None:
    from redis import Redis

    from tests.integration import REDIS_URL

    user = sign_in(api)
    entry = new_entry(api, user)
    key = str(uuid.uuid4())
    first = log(api, user, entry, key=key)
    assert log(api, user, entry, key=key).json() == first.json()

    assert REDIS_URL is not None
    Redis.from_url(REDIS_URL).flushdb()
    repeated = log(api, user, entry, key=key)

    assert repeated.status_code == 201
    assert repeated.json() == first.json()
    assert session_count() == 1
    assert [event_type for event_type, _ in outbox()].count("reading_session_logged") == 1


# --- SRS-FUN-16: статистика --------------------------------------------------------------


def test_srs_fun_16_stats_sum_sessions_within_period(api: TestClient) -> None:
    user, stranger = sign_in(api), sign_in(api, "other@example.com")
    entry = new_entry(api, user)
    now = today()
    log(api, user, entry, pages=(1, 20), minutes=30)
    log(api, user, entry, pages=(21, 25), minutes=10)
    log(api, user, entry, pages=(26, 35), minutes=15, day=now - timedelta(days=7))

    day = stats(api, user, "day")
    assert (day["from"], day["to"]) == (now.isoformat(), now.isoformat())
    assert (day["pages"], day["minutes"], day["finishedEditions"]) == (25, 40, 0)
    # Рівно тиждень тому — завжди попередній календарний тиждень.
    assert stats(api, user, "week")["pages"] == 25
    assert stats(api, user, "week", now - timedelta(days=7))["pages"] == 10
    assert stats(api, stranger, "year")["pages"] == 0


def test_srs_fun_16_finished_editions_use_user_timezone(api: TestClient) -> None:
    user = sign_in(api)
    entry = new_entry(api, user)
    changed = change(api, user, entry, "finished")
    assert changed.status_code == 200
    # 22:30 UTC 30 червня — це вже 01:30 1 липня в Києві.
    sql("UPDATE library.library_entries SET finished_at = '2026-06-30T22:30:00Z'")

    assert stats(api, user, "month", date(2026, 6, 15))["finishedEditions"] == 0
    assert stats(api, user, "month", date(2026, 7, 15))["finishedEditions"] == 1
    # Помилково позначену книгу повернули до читання: прочитаною вона більше не рахується.
    change(api, user, changed.json(), "reading")
    assert stats(api, user, "month", date(2026, 7, 15))["finishedEditions"] == 0


def test_stats_reject_unknown_period_and_out_of_range_date(api: TestClient) -> None:
    user = sign_in(api)

    for params in ({}, {"period": "decade"}, {"period": "week", "date": "9999-12-31"}):
        assert api.get("/api/v1/stats", params=params, headers=user).status_code == 422
    assert api.get("/api/v1/stats", params={"period": "day"}).status_code == 401


# --- Роль модуля -------------------------------------------------------------------------


def test_joined_transaction_returns_to_the_outer_role(migrated_database: str) -> None:
    async def scenario(database: ModuleDatabase) -> list[str]:
        library = ModuleDatabase(database._engine, "library")
        role = sa.text("SELECT current_user::text")
        async with database.transaction() as conn:
            roles = [str(await conn.scalar(role))]
            async with library.role_in(conn):
                roles.append(str(await conn.scalar(role)))
            roles.append(str(await conn.scalar(role)))
        return roles

    assert in_database("reading", scenario) == [
        "babelshelf_reading",
        "babelshelf_library",
        "babelshelf_reading",
    ]
