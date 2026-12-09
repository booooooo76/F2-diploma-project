"""Маршрути модуля catalog: GET /editions і GET /editions/{id} (API-REQ-09, API-REQ-10)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from babelshelf.modules.catalog.application.search import CatalogService
from babelshelf.modules.catalog.composition import CatalogModule
from babelshelf.modules.catalog.domain.errors import (
    CatalogUnavailableError,
    EditionNotFoundError,
)
from babelshelf.modules.catalog.domain.model import (
    MAX_QUERY_LENGTH,
    MIN_QUERY_LENGTH,
    Edition,
    is_valid_isbn13,
)
from babelshelf.modules.identity.api import CurrentUser, current_user
from babelshelf.shared.problems import ProblemError


class EditionResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: uuid.UUID
    isbn13: str | None
    title: str
    authors: list[str]
    language: str | None
    page_count: int | None
    genres: list[str]
    cover_url: str | None

    @classmethod
    def of(cls, e: Edition) -> "EditionResponse":
        return cls(
            id=e.id,
            isbn13=e.isbn13,
            title=e.title,
            authors=list(e.authors),
            language=e.language,
            page_count=e.page_count,
            genres=list(e.genres),
            cover_url=e.cover_url,
        )


class EditionSearchResponse(BaseModel):
    items: list[EditionResponse]


def _service(request: Request) -> CatalogService:
    module: CatalogModule = request.app.state.catalog
    return module.service


Service = Annotated[CatalogService, Depends(_service)]
User = Annotated[CurrentUser, Depends(current_user)]

router = APIRouter(prefix="/editions", tags=["catalog"])


def _invalid(field: str, message: str) -> ProblemError:
    return ProblemError(422, "Validation Failed", errors=[{"field": field, "message": message}])


@router.get("", operation_id="searchEditions", response_model=EditionSearchResponse)
async def search_editions(
    service: Service,
    _: User,
    q: Annotated[
        str | None, Query(min_length=MIN_QUERY_LENGTH, max_length=MAX_QUERY_LENGTH)
    ] = None,
    isbn: Annotated[str | None, Query(pattern=r"^97[89][0-9]{10}$")] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
) -> EditionSearchResponse:
    if (q is None) == (isbn is None):
        raise _invalid("query", "Pass exactly one of 'q' or 'isbn'")
    if isbn is not None and not is_valid_isbn13(isbn):
        raise _invalid("query.isbn", "Invalid ISBN-13 check digit")
    try:
        found = await service.search_isbn(isbn) if isbn else await service.search(q or "", limit)
    except CatalogUnavailableError:
        raise ProblemError(
            503,
            "Service Unavailable",
            "Bibliographic sources are unavailable",
            headers={"Retry-After": "30"},
        ) from None
    return EditionSearchResponse(items=[EditionResponse.of(e) for e in found[:limit]])


@router.get("/{edition_id}", operation_id="getEdition", response_model=EditionResponse)
async def get_edition(edition_id: uuid.UUID, service: Service, _: User) -> EditionResponse:
    try:
        return EditionResponse.of(await service.get(edition_id))
    except EditionNotFoundError:
        raise ProblemError(404, "Not Found") from None
