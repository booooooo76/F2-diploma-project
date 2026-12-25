"""Відповіді про помилки у форматі RFC 9457 (ProblemDetailsHandler, розділ 2.3.2).

Відповідь не містить стеку викликів, SQL і шляхів файлів; для помилок 5xx
клієнт отримує лише Correlation ID, а подробиці записуються в журнал.
"""

import logging
import socket
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from babelshelf.shared.request_context import REQUEST_ID_HEADER, current_request_id

PROBLEM_JSON = "application/problem+json"

logger = logging.getLogger("babelshelf.errors")


class ProblemError(Exception):
    """Очікувана помилка сценарію, що перетворюється на відповідь problem+json."""

    def __init__(
        self,
        status: int,
        title: str,
        detail: str | None = None,
        *,
        errors: list[dict[str, str]] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(title)
        self.status = status
        self.title = title
        self.detail = detail
        self.errors = errors
        self.headers = headers


def problem_response(
    status: int,
    title: str | None = None,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title or HTTPStatus(status).phrase,
        "status": status,
    }
    if detail:
        body["detail"] = detail
    response_headers = dict(headers or {})
    request_id = current_request_id()
    if request_id:
        body["instance"] = f"urn:uuid:{request_id}"
        response_headers[REQUEST_ID_HEADER] = request_id
    if errors:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=response_headers)


async def _handle_problem(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(ProblemError, exc)
    return problem_response(exc.status, exc.title, exc.detail, exc.errors, exc.headers)


async def _handle_http(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(StarletteHTTPException, exc)
    detail = exc.detail if isinstance(exc.detail, str) and exc.status_code < 500 else None
    return problem_response(exc.status_code, detail=detail, headers=exc.headers)


async def _handle_validation(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(RequestValidationError, exc)
    errors = [
        {"field": ".".join(str(part) for part in err["loc"]), "message": err["msg"]}
        for err in exc.errors()
    ]
    return problem_response(422, "Validation Failed", errors=errors)


_UNAVAILABLE_SQLSTATES = ("08", "53", "57")
"""Класи SQLSTATE: розрив з’єднання, брак ресурсів, скасування за statement_timeout."""


async def _handle_database(request: Request, exc: Exception) -> JSONResponse:
    """Тимчасова недоступність PostgreSQL — 503 з Retry-After; інші помилки SQL — 500."""
    if isinstance(exc, DBAPIError):
        sqlstate = str(getattr(exc.orig, "sqlstate", None) or "")
        if not exc.connection_invalidated and not sqlstate.startswith(_UNAVAILABLE_SQLSTATES):
            return await _handle_unexpected(request, exc)
    logger.warning("Database unavailable, request_id=%s", current_request_id(), exc_info=exc)
    return problem_response(503, headers={"Retry-After": "2"})


async def _handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error, request_id=%s", current_request_id(), exc_info=exc)
    return problem_response(500)


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ProblemError, _handle_problem)
    app.add_exception_handler(StarletteHTTPException, _handle_http)
    app.add_exception_handler(RequestValidationError, _handle_validation)
    # Збої мережі до PostgreSQL asyncpg піднімає без обгортки SQLAlchemy: відмова або розрив
    # з’єднання, невідоме ім’я хоста (контейнер зупинено), тайм-аут (сервер завис).
    for database_error in (
        DBAPIError,
        PoolTimeoutError,
        ConnectionError,
        socket.gaierror,
        TimeoutError,
    ):
        app.add_exception_handler(database_error, _handle_database)
    app.add_exception_handler(Exception, _handle_unexpected)
