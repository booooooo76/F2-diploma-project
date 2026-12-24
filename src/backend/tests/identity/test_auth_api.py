"""Інтеграційні тести /auth/* і /me на справжніх PostgreSQL і Redis.

Кожен тест названо за вимогою SRS, яку він перевіряє (розділ 4 srs.md:
«кожна вимога покрита щонайменше одним тестом із позначкою ID вимоги»).
"""

from typing import Any

from fastapi.testclient import TestClient

from tests.integration import DATABASE_URL, execute_sql, requires_infrastructure

pytestmark = requires_infrastructure

EMAIL = "Reader@Example.com"
PASSWORD = "корінці на полиці 2026"


def register(api: TestClient, email: str = EMAIL, password: str = PASSWORD, **extra: Any) -> Any:
    body = {"email": email, "password": password, "privacyNoticeAccepted": True, **extra}
    return api.post("/api/v1/auth/register", json=body)


def login(api: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return api.post("/api/v1/auth/login", json={"email": email, "password": password})


def refresh_with(api: TestClient, token: str | None) -> Any:
    """Надіслати конкретний refresh-токен (як зловмисник із викраденою cookie)."""
    api.cookies.clear()
    return api.post("/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={token}"})


def auth_events() -> list[str]:
    assert DATABASE_URL is not None
    rows = execute_sql(
        DATABASE_URL, "SELECT event_type::text FROM identity.auth_events ORDER BY id"
    )
    return [str(row[0]) for row in rows]


# --- SRS-FUN-01: реєстрація --------------------------------------------------------------


def test_srs_fun_01_register_creates_reader_without_exposing_hash(api: TestClient) -> None:
    response = register(api)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "reader@example.com"
    assert body["role"] == "reader"
    assert body["tone"] == "classic"
    assert body["timezone"] == "Europe/Kyiv"
    assert "password" not in response.text
    assert "passwordHash" not in body


def test_srs_fun_01_duplicate_email_ignoring_case_is_conflict(api: TestClient) -> None:
    register(api)

    response = register(api, email="READER@example.com")

    assert response.status_code == 409


def test_srs_nfr_sec_01_short_and_compromised_passwords_are_rejected(api: TestClient) -> None:
    assert register(api, password="short").status_code == 422

    response = register(api, password="password1234")

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "body.password"


def test_srs_nfr_sec_02_password_is_stored_as_argon2id(api: TestClient) -> None:
    register(api)
    assert DATABASE_URL is not None

    [(stored,)] = execute_sql(DATABASE_URL, "SELECT password_hash FROM identity.users")

    assert str(stored).startswith("$argon2id$v=19$m=19456,t=2,p=1$")


def test_register_rejects_role_field_and_missing_privacy_consent(api: TestClient) -> None:
    assert register(api, role="admin").status_code == 422
    response = api.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 422


# --- SRS-FUN-02: вхід --------------------------------------------------------------------


def test_srs_fun_02_login_returns_access_token_and_secure_refresh_cookie(api: TestClient) -> None:
    register(api)

    response = login(api)

    assert response.status_code == 200
    body = response.json()
    assert body["tokenType"] == "Bearer"
    assert body["expiresIn"] == 900
    cookie = response.headers["set-cookie"]
    expected = ("refresh_token=", "HttpOnly", "Secure", "SameSite=strict", "Path=/api/v1/auth")
    for attribute in expected:
        assert attribute in cookie
    assert response.headers["cache-control"] == "no-store"

    me = api.get("/api/v1/me", headers={"Authorization": f"Bearer {body['accessToken']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "reader@example.com"
    assert auth_events() == ["login_succeeded"]


def test_wrong_password_and_unknown_email_get_identical_answer(api: TestClient) -> None:
    register(api)

    wrong_password = login(api, password="wrong password value")
    unknown_email = login(api, email="nobody@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["detail"] == unknown_email.json()["detail"]
    assert auth_events() == ["login_failed", "login_failed"]


def test_srs_nfr_sec_04_five_failures_lock_login_even_with_correct_password(
    api: TestClient,
) -> None:
    register(api)
    for _ in range(5):
        assert login(api, password="wrong password value").status_code == 401

    response = login(api)

    assert response.status_code == 429
    assert 0 < int(response.headers["retry-after"]) <= 900


def test_srs_nfr_sec_04_auth_endpoints_limited_to_20_requests_per_minute_per_ip(
    api: TestClient,
) -> None:
    statuses = [api.post("/api/v1/auth/refresh").status_code for _ in range(21)]

    assert statuses[:20] == [401] * 20
    assert statuses[20] == 429


def test_srs_nfr_sec_05_api_limited_to_60_requests_per_minute_per_user(api: TestClient) -> None:
    register(api)
    headers = {"Authorization": f"Bearer {login(api).json()['accessToken']}"}

    responses = [api.get("/api/v1/me", headers=headers) for _ in range(75)]

    # Відро поповнюється на жетон за секунду, тому дозволено 60 і ще кілька запитів.
    allowed = [r.status_code for r in responses].index(429)
    assert 60 <= allowed < 75
    assert int(responses[allowed].headers["retry-after"]) >= 1


def test_srs_nfr_sec_10_security_events_keep_ip_and_request_id_but_no_personal_data(
    api: TestClient,
) -> None:
    register(api)
    request_id = login(api).headers["x-request-id"]

    assert DATABASE_URL is not None
    [row] = execute_sql(DATABASE_URL, "SELECT to_jsonb(e)::text FROM identity.auth_events e")

    assert request_id in str(row[0])
    assert "login_succeeded" in str(row[0])
    assert "reader@example.com" not in str(row[0]).lower()


# --- SRS-FUN-03: ротація refresh-токенів -------------------------------------------------


def test_srs_fun_03_refresh_rotates_token(api: TestClient) -> None:
    register(api)
    login(api)
    first_cookie = api.cookies.get("refresh_token")

    response = api.post("/api/v1/auth/refresh")

    assert response.status_code == 200
    assert response.json()["accessToken"]
    assert api.cookies.get("refresh_token") != first_cookie


def test_srs_nfr_sec_03_reused_refresh_token_revokes_whole_session(api: TestClient) -> None:
    register(api)
    login(api)
    stolen = api.cookies.get("refresh_token")
    assert api.post("/api/v1/auth/refresh").status_code == 200
    current = api.cookies.get("refresh_token")

    reuse = refresh_with(api, stolen)
    after_reuse = refresh_with(api, current)

    assert reuse.status_code == 401
    assert after_reuse.status_code == 401
    assert "refresh_reuse_detected" in auth_events()


# --- SRS-FUN-04: вихід -------------------------------------------------------------------


def test_srs_fun_04_logout_revokes_refresh_token_and_clears_cookie(api: TestClient) -> None:
    register(api)
    login(api)
    token = api.cookies.get("refresh_token")

    response = api.post("/api/v1/auth/logout")

    assert response.status_code == 204
    assert 'refresh_token=""' in response.headers["set-cookie"]
    assert refresh_with(api, token).status_code == 401
    assert auth_events()[-1] == "logout"


# --- AuthenticationDependency і профіль --------------------------------------------------


def test_me_requires_valid_bearer_token(api: TestClient) -> None:
    assert api.get("/api/v1/me").status_code == 401
    response = api.get("/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_patch_me_changes_tone_and_validates_timezone(api: TestClient) -> None:
    register(api)
    token = login(api).json()["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    changed = api.patch("/api/v1/me", json={"tone": "ironic"}, headers=headers)
    bad_zone = api.patch("/api/v1/me", json={"timezone": "Mars/Olympus"}, headers=headers)
    empty = api.patch("/api/v1/me", json={}, headers=headers)

    assert changed.status_code == 200
    assert changed.json()["tone"] == "ironic"
    assert bad_zone.status_code == 422
    assert empty.status_code == 422
