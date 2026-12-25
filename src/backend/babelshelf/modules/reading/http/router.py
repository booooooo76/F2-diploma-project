"""Маршрути модуля reading: POST /reading-sessions, GET /stats."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from babelshelf.modules.identity.api import CurrentUser, current_user
from babelshelf.modules.reading.composition import ReadingModule
from babelshelf.modules.reading.domain.errors import (
    BookNotBeingReadError,
    EntryNotFoundError,
    InvalidSessionError,
)
from babelshelf.modules.reading.domain.model import (
    Period,
    ReadingSession,
    ReadingStats,
    SessionInput,
)
from babelshelf.shared.idempotency import IdempotencyKey
from babelshelf.shared.problems import ProblemError


class _Dto(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ReadingSessionCreate(_Dto):
    library_entry_id: uuid.UUID
    session_date: date
    duration_min: Annotated[int, Field(ge=1, le=1440)]
    page_from: Annotated[int, Field(ge=1, le=10_000)]
    page_to: Annotated[int, Field(ge=1, le=10_000)]


class ReadingSessionResponse(_Dto):
    id: uuid.UUID
    library_entry_id: uuid.UUID
    session_date: date
    duration_min: int
    page_from: int
    page_to: int
    created_at: datetime

    @classmethod
    def of(cls, session: ReadingSession) -> "ReadingSessionResponse":
        return cls(
            id=session.id,
            library_entry_id=session.library_entry_id,
            session_date=session.session_date,
            duration_min=session.duration_min,
            page_from=session.page_from,
            page_to=session.page_to,
            created_at=session.created_at,
        )


class ReadingStatsResponse(_Dto):
    period: Period
    first_day: Annotated[date, Field(alias="from")]
    last_day: Annotated[date, Field(alias="to")]
    pages: int
    minutes: int
    finished_editions: int

    @classmethod
    def of(cls, stats: ReadingStats) -> "ReadingStatsResponse":
        return cls(
            period=stats.period,
            first_day=stats.first_day,
            last_day=stats.last_day,
            pages=stats.pages,
            minutes=stats.minutes,
            finished_editions=stats.finished_editions,
        )


def _module(request: Request) -> ReadingModule:
    module: ReadingModule = request.app.state.reading
    return module


Module = Annotated[ReadingModule, Depends(_module)]
User = Annotated[CurrentUser, Depends(current_user)]

router = APIRouter(tags=["reading"])


@router.post(
    "/reading-sessions",
    operation_id="createReadingSession",
    status_code=201,
    response_model=ReadingSessionResponse,
)
async def create_session(
    body: ReadingSessionCreate, module: Module, user: User, idempotency_key: IdempotencyKey
) -> Response:
    async def action() -> tuple[int, Any]:
        data = SessionInput(
            library_entry_id=body.library_entry_id,
            session_date=body.session_date,
            duration_min=body.duration_min,
            page_from=body.page_from,
            page_to=body.page_to,
        )
        try:
            session = await module.service.log_session(user, data, idempotency_key)
        except EntryNotFoundError:
            raise ProblemError(404, "Not Found", "Library entry not found") from None
        except BookNotBeingReadError:
            raise ProblemError(
                409, "Conflict", "The book is finished or abandoned; set its status to reading"
            ) from None
        except InvalidSessionError as error:
            raise ProblemError(
                422,
                "Validation Failed",
                errors=[{"field": f"body.{error.field}", "message": error.message}],
            ) from None
        return 201, ReadingSessionResponse.of(session).model_dump(mode="json", by_alias=True)

    return await module.idempotency.run(
        user.id, "createReadingSession", idempotency_key, body.model_dump(mode="json"), action
    )


@router.get("/stats", operation_id="getReadingStats", response_model=ReadingStatsResponse)
async def get_stats(
    module: Module,
    user: User,
    period: Annotated[Period, Query()],
    day: Annotated[
        date | None, Query(alias="date", ge=date(2000, 1, 1), le=date(2100, 12, 31))
    ] = None,
) -> ReadingStatsResponse:
    return ReadingStatsResponse.of(await module.service.stats(user, period, day))
