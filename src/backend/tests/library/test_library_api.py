"""Бібліотека на справжніх PostgreSQL і Redis: /library, outbox, ролі СУБД."""

import asyncio
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from babelshelf.modules.catalog.adapters.sql import SqlEditionRepository
from babelshelf.shared import database as database_module
from babelshelf.shared.database import ModuleDatabase
from tests.catalog.fakes import candidate
from tests.integration import DATABASE_URL, execute_sql, requires_infrastructure

pytestmark = requires_infrastructure

Headers = dict[str, str]


def in_database(module: str, action: Callable[[ModuleDatabase], Any]) -> Any:
    async def scenario() -> Any:
        assert DATABASE_URL is not None
        engine = create_async_engine(DATABASE_URL)
        try:
            return await action(ModuleDatabase(engine, module))
        finally:
            await engine.dispose()

    return asyncio.run(scenario())


def seed_edition(source_id: str = "g1", **kwargs: Any) -> str:
    [edition] = in_database(
        "catalog",
        lambda db: SqlEditionRepository(db).upsert([candidate(source_id, **kwargs)]),
    )
    return str(edition.id)


def sign_in(api: TestClient, email: str = "reader@example.com") -> Headers:
    body = {"email": email, "password": "корінці на полиці 2026"}
    api.post("/api/v1/auth/register", json={**body, "privacyNoticeAccepted": True})
    token = api.post("/api/v1/auth/login", json=body).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def add(
    api: TestClient, user: Headers, edition_id: str, status: str = "planned", key: str | None = None
) -> Any:
    return api.post(
        "/api/v1/library",
        json={"editionId": edition_id, "status": status},
        headers={**user, "Idempotency-Key": key or str(uuid.uuid4())},
    )


def change(api: TestClient, user: Headers, entry: dict[str, Any], status: str) -> Any:
    return api.patch(
        f"/api/v1/library/{entry['id']}",
        json={"status": status},
        headers={**user, "If-Match": f'"{entry["version"]}"'},
    )


def outbox() -> list[tuple[str, dict[str, Any]]]:
    assert DATABASE_URL is not None
    rows = execute_sql(
        DATABASE_URL, "SELECT event_type::text, payload FROM messaging.outbox_events ORDER BY id"
    )
    return [(str(row[0]), row[1]) for row in rows]  # type: ignore[misc]


# --- SRS-FUN-08: додавання ---------------------------------------------------------------


def test_srs_fun_08_add_edition_creates_entry_and_event(api: TestClient) -> None:
    user = sign_in(api)
    edition_id = seed_edition()

    response = add(api, user, edition_id, "reading")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "reading"
    assert body["version"] == 1
    assert body["edition"]["title"] == "Тіні забутих предків"
    [(event_type, payload)] = outbox()
    assert event_type == "library_entry_added"
    assert payload["edition_id"] == edition_id
    assert payload["status"] == "reading"
    assert payload["timezone"] == "Europe/Kyiv"
    assert payload["local_date"]


def test_duplicate_edition_is_conflict_without_second_event(api: TestClient) -> None:
    user = sign_in(api)
    edition_id = seed_edition()
    add(api, user, edition_id)

    assert add(api, user, edition_id).status_code == 409
    assert len(outbox()) == 1


def test_unknown_edition_is_404(api: TestClient) -> None:
    assert add(api, sign_in(api), str(uuid.uuid4())).status_code == 404


# --- SRS-NFR-REL-03: ідемпотентність -----------------------------------------------------


def test_srs_nfr_rel_03_repeat_with_same_key_returns_original_response(api: TestClient) -> None:
    user = sign_in(api)
    edition_id = seed_edition()
    key = str(uuid.uuid4())

    first = add(api, user, edition_id, key=key)
    second = add(api, user, edition_id, key=key)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert len(outbox()) == 1


def test_same_key_with_other_body_is_rejected(api: TestClient) -> None:
    user = sign_in(api)
    edition_id = seed_edition()
    key = str(uuid.uuid4())
    add(api, user, edition_id, "planned", key=key)

    assert add(api, user, edition_id, "reading", key=key).status_code == 422


def test_failed_request_releases_the_key(api: TestClient) -> None:
    user = sign_in(api)
    key = str(uuid.uuid4())
    missing = str(uuid.uuid4())

    assert add(api, user, missing, key=key).status_code == 404
    assert add(api, user, missing, key=key).status_code == 404


def test_key_is_scoped_to_user_and_required(api: TestClient) -> None:
    edition_id = seed_edition()
    key = str(uuid.uuid4())
    first, second = sign_in(api), sign_in(api, "other@example.com")

    mine = add(api, first, edition_id, key=key).json()
    theirs = add(api, second, edition_id, key=key).json()

    assert mine["id"] != theirs["id"]
    body = {"editionId": edition_id, "status": "planned"}
    assert api.post("/api/v1/library", json=body, headers=first).status_code == 422


def test_parallel_adds_create_one_entry(api: TestClient) -> None:
    user = sign_in(api)
    edition_id = seed_edition()

    with ThreadPoolExecutor(5) as pool:
        codes = sorted(
            r.status_code for r in pool.map(lambda _: add(api, user, edition_id), range(5))
        )

    assert codes == [201, 409, 409, 409, 409]
    assert len(outbox()) == 1


# --- SRS-FUN-09: зміна статусу -----------------------------------------------------------


def test_srs_fun_09_finish_emits_finished_event_only_once(api: TestClient) -> None:
    user = sign_in(api)
    entry = add(api, user, seed_edition(), "reading").json()

    for status in ("finished", "reading", "finished"):
        response = change(api, user, entry, status)
        assert response.status_code == 200
        entry = response.json()

    assert entry["version"] == 4
    assert response.headers["etag"] == '"4"'
    types = [event_type for event_type, _ in outbox()]
    assert types.count("library_entry_status_changed") == 3
    assert types.count("library_entry_finished") == 1
    finished = next(p for t, p in outbox() if t == "library_entry_finished")
    assert finished["genre_ids"] == [4]
    assert finished["page_count"] == 120
    changed = next(p for t, p in outbox() if t == "library_entry_status_changed")
    assert (changed["from_status"], changed["to_status"]) == ("reading", "finished")


def test_same_status_changes_neither_version_nor_outbox(api: TestClient) -> None:
    user = sign_in(api)
    entry = add(api, user, seed_edition(), "planned").json()

    response = change(api, user, entry, "planned")

    assert response.status_code == 200
    assert response.json()["version"] == 1
    assert len(outbox()) == 1


def test_stale_version_is_412_and_malformed_etag_is_422(api: TestClient) -> None:
    user = sign_in(api)
    entry = add(api, user, seed_edition()).json()
    change(api, user, entry, "reading")

    assert change(api, user, entry, "finished").status_code == 412
    url = f"/api/v1/library/{entry['id']}"
    bad = api.patch(url, json={"status": "reading"}, headers={**user, "If-Match": "latest"})
    assert bad.status_code == 422
    assert api.patch(url, json={"status": "reading"}, headers=user).status_code == 422


def test_parallel_status_changes_apply_once(api: TestClient) -> None:
    user = sign_in(api)
    entry = add(api, user, seed_edition(), "reading").json()

    with ThreadPoolExecutor(5) as pool:
        codes = sorted(
            r.status_code
            for r in pool.map(lambda _: change(api, user, entry, "finished"), range(5))
        )

    assert codes == [200, 412, 412, 412, 412]
    assert [t for t, _ in outbox()].count("library_entry_finished") == 1


# --- SRS-NFR-SEC-06: доступ до записів ---------------------------------------------------


def test_srs_nfr_sec_06_foreign_entry_is_404_and_not_listed(api: TestClient) -> None:
    owner, stranger = sign_in(api), sign_in(api, "other@example.com")
    entry = add(api, owner, seed_edition()).json()

    assert change(api, stranger, entry, "abandoned").status_code == 404
    assert api.get("/api/v1/library", headers=stranger).json()["total"] == 0
    assert api.get("/api/v1/library").status_code == 401


def test_list_filters_by_status_and_paginates(api: TestClient) -> None:
    user = sign_in(api)
    for number in range(3):
        add(api, user, seed_edition(f"p{number}"), "planned")
    add(api, user, seed_edition("grave"), "abandoned")

    page = api.get("/api/v1/library?status=planned&limit=2&page=2", headers=user).json()
    graveyard = api.get("/api/v1/library?status=abandoned", headers=user).json()

    assert (page["total"], len(page["items"])) == (3, 1)
    assert graveyard["total"] == 1


# --- Ролі СУБД (підрозділ 2.1.1) ---------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM identity.users",
        "SELECT * FROM catalog.editions",
        "SELECT * FROM messaging.outbox_events",
        "DELETE FROM messaging.outbox_events",
    ],
)
def test_library_role_cannot_touch_foreign_data(migrated_database: str, statement: str) -> None:
    async def attempt(db: ModuleDatabase) -> None:
        async with db.transaction() as conn:
            await conn.execute(sa.text(statement))

    with pytest.raises(DBAPIError, match="permission denied"):
        in_database("library", attempt)


def test_role_and_timeout_do_not_leak_to_the_next_transaction(migrated_database: str) -> None:
    async def scenario() -> tuple[str, str]:
        engine = create_async_engine(migrated_database, pool_size=1, max_overflow=0)
        async with ModuleDatabase(engine, "library").transaction() as conn:
            inside = await conn.scalar(sa.text("SELECT current_user::text"))
        async with engine.connect() as conn:
            outside = await conn.scalar(sa.text("SELECT current_user::text"))
        await engine.dispose()
        return str(inside), str(outside)

    inside, outside = asyncio.run(scenario())

    assert inside == "babelshelf_library"
    assert outside != inside


def test_slow_statement_becomes_503_with_retry_after(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database_module, "STATEMENT_TIMEOUT_MS", 50)
    app: Any = api.app

    async def slow() -> None:
        async with ModuleDatabase(app.state.engine, "library").transaction() as conn:
            await conn.execute(sa.text("SELECT pg_sleep(2)"))

    app.add_api_route("/slow", slow)

    response = api.get("/slow")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "2"
