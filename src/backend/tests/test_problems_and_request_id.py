"""RequestContextMiddleware і ProblemDetailsHandler (таблиця 2.3 пояснювальної записки)."""

import socket
import uuid

import pytest
from fastapi import FastAPI

from babelshelf.shared.request_context import REQUEST_ID_HEADER
from tests.conftest import ClientFactory


def test_valid_client_request_id_is_echoed(make_client: ClientFactory) -> None:
    request_id = str(uuid.uuid4())

    response = make_client().get("/api/v1/health", headers={REQUEST_ID_HEADER: request_id})

    assert response.headers[REQUEST_ID_HEADER] == request_id


def test_non_uuid_request_id_is_replaced(make_client: ClientFactory) -> None:
    response = make_client().get("/api/v1/health", headers={REQUEST_ID_HEADER: "' OR 1=1"})

    generated = response.headers[REQUEST_ID_HEADER]
    assert generated != "' OR 1=1"
    assert uuid.UUID(generated)


def test_unknown_route_returns_problem_json(make_client: ClientFactory) -> None:
    response = make_client().get("/api/v1/no-such-route")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["title"] == "Not Found"
    assert body["instance"] == f"urn:uuid:{response.headers[REQUEST_ID_HEADER]}"


def test_unhandled_error_hides_details_but_keeps_request_id(
    make_client: ClientFactory,
) -> None:
    client = make_client()
    app = client.app
    assert isinstance(app, FastAPI)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("SELECT secret FROM users; C:\\path\\to\\file.py")

    response = client.get("/boom")

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert "secret" not in response.text
    assert "file.py" not in response.text
    request_id = response.headers[REQUEST_ID_HEADER]
    assert response.json()["instance"] == f"urn:uuid:{request_id}"


def test_validation_error_lists_fields(make_client: ClientFactory) -> None:
    client = make_client()
    app = client.app
    assert isinstance(app, FastAPI)

    @app.get("/echo")
    async def echo(pages: int) -> dict[str, int]:
        return {"pages": pages}

    response = client.get("/echo", params={"pages": "many"})

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "query.pages"


@pytest.mark.parametrize(
    "error", [ConnectionRefusedError(), ConnectionResetError(), socket.gaierror(), TimeoutError()]
)
def test_unreachable_database_returns_503_with_retry_after(
    make_client: ClientFactory, error: OSError
) -> None:
    client = make_client()
    app = client.app
    assert isinstance(app, FastAPI)

    @app.get("/query")
    async def query() -> None:
        raise error

    response = client.get("/query")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "2"
