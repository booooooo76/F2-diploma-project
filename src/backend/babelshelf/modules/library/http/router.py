"""Маршрути модуля library: GET і POST /library, PATCH /library/{entryId}."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from babelshelf.modules.catalog.api import EditionResponse
from babelshelf.modules.identity.api import CurrentUser, current_user
from babelshelf.modules.library.application.services import EntryWithEdition
from babelshelf.modules.library.composition import LibraryModule
from babelshelf.modules.library.domain.errors import (
    EditionAlreadyInLibraryError,
    EntryNotFoundError,
    UnknownEditionError,
    VersionConflictError,
)
from babelshelf.modules.library.domain.model import EntryStatus
from babelshelf.shared.idempotency import IdempotencyKey
from babelshelf.shared.problems import ProblemError


class _Dto(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class LibraryEntryCreate(_Dto):
    edition_id: uuid.UUID
    status: EntryStatus


class LibraryEntryPatch(_Dto):
    status: EntryStatus


class LibraryEntryResponse(_Dto):
    id: uuid.UUID
    edition: EditionResponse
    status: EntryStatus
    added_at: datetime
    updated_at: datetime
    version: int

    @classmethod
    def of(cls, item: EntryWithEdition) -> "LibraryEntryResponse":
        entry = item.entry
        return cls(
            id=entry.id,
            edition=EditionResponse.of(item.edition),
            status=entry.status,
            added_at=entry.added_at,
            updated_at=entry.updated_at,
            version=entry.version,
        )


class LibraryEntryPageResponse(_Dto):
    items: list[LibraryEntryResponse]
    page: int
    limit: int
    total: int


def _module(request: Request) -> LibraryModule:
    module: LibraryModule = request.app.state.library
    return module


Module = Annotated[LibraryModule, Depends(_module)]
User = Annotated[CurrentUser, Depends(current_user)]

router = APIRouter(prefix="/library", tags=["library"])

_ETAG = re.compile(r'^"(\d{1,9})"$')


def _etag(version: int) -> str:
    return f'"{version}"'


def _parse_if_match(value: str) -> int:
    match = _ETAG.match(value.strip())
    if match is None:
        raise ProblemError(
            422,
            "Validation Failed",
            errors=[{"field": "header.If-Match", "message": 'Expected an ETag such as "3"'}],
        )
    return int(match.group(1))


@router.get(
    "",
    operation_id="listLibraryEntries",
    response_model=LibraryEntryPageResponse,
    response_model_exclude_none=True,
)
async def list_entries(
    module: Module,
    user: User,
    status: Annotated[EntryStatus | None, Query()] = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> LibraryEntryPageResponse:
    result = await module.service.page(user.id, status, page, limit)
    return LibraryEntryPageResponse(
        items=[LibraryEntryResponse.of(item) for item in result.items],
        page=page,
        limit=limit,
        total=result.total,
    )


@router.post(
    "", operation_id="addLibraryEntry", status_code=201, response_model=LibraryEntryResponse
)
async def add_entry(
    body: LibraryEntryCreate, module: Module, user: User, idempotency_key: IdempotencyKey
) -> Response:
    async def action() -> tuple[int, Any]:
        try:
            added = await module.service.add(user, body.edition_id, body.status)
        except UnknownEditionError:
            raise ProblemError(404, "Not Found", "Edition not found") from None
        except EditionAlreadyInLibraryError:
            raise ProblemError(409, "Conflict", "Edition is already in the library") from None
        response = LibraryEntryResponse.of(added)
        return 201, response.model_dump(mode="json", by_alias=True, exclude_none=True)

    return await module.idempotency.run(
        user.id, "addLibraryEntry", idempotency_key, body.model_dump(mode="json"), action
    )


@router.patch(
    "/{entry_id}",
    operation_id="updateLibraryEntry",
    response_model=LibraryEntryResponse,
    response_model_exclude_none=True,
)
async def update_entry(
    entry_id: uuid.UUID,
    body: LibraryEntryPatch,
    module: Module,
    user: User,
    response: Response,
    if_match: Annotated[str, Header(alias="If-Match")],
) -> LibraryEntryResponse:
    expected_version = _parse_if_match(if_match)
    try:
        updated = await module.service.change_status(user, entry_id, body.status, expected_version)
    except EntryNotFoundError:
        raise ProblemError(404, "Not Found") from None
    except VersionConflictError:
        raise ProblemError(
            412, "Precondition Failed", "The entry was changed since it was read"
        ) from None
    response.headers["ETag"] = _etag(updated.entry.version)
    return LibraryEntryResponse.of(updated)
