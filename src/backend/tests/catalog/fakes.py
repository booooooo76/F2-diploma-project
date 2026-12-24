"""Тестові дублери портів catalog: джерела, запобіжник, кеш, сховище в пам’яті."""

import uuid
from collections.abc import Sequence

from babelshelf.modules.catalog.domain.errors import SourceUnavailableError
from babelshelf.modules.catalog.domain.model import Edition, EditionCandidate, EditionSource


def candidate(
    source_id: str = "g1",
    title: str = "Тіні забутих предків",
    source: EditionSource = EditionSource.GOOGLE_BOOKS,
    isbn13: str | None = None,
    genres: tuple[str, ...] = ("general_fiction",),
) -> EditionCandidate:
    return EditionCandidate(
        source=source,
        source_id=source_id,
        title=title,
        authors=("Михайло Коцюбинський",),
        isbn13=isbn13,
        page_count=120,
        genres=genres,
    )


class FakeSource:
    """Джерело, що віддає заготовлені відповіді по черзі; виняток — імітація збою."""

    def __init__(self, name: str, *responses: list[EditionCandidate] | Exception) -> None:
        self.name = name
        self._responses = list(responses)
        self.calls: list[str] = []

    async def _next(self, query: str) -> list[EditionCandidate]:
        self.calls.append(query)
        response = self._responses.pop(0) if self._responses else []
        if isinstance(response, Exception):
            raise response
        return response

    async def search(self, query: str, limit: int) -> list[EditionCandidate]:
        return await self._next(query)

    async def search_isbn(self, isbn13: str) -> list[EditionCandidate]:
        return await self._next(f"isbn:{isbn13}")


def down() -> SourceUnavailableError:
    return SourceUnavailableError("HTTP 503")


class FakeBreaker:
    def __init__(self, is_open: bool = False) -> None:
        self.is_open = is_open
        self.successes = 0
        self.failures = 0

    async def allow_request(self) -> bool:
        return not self.is_open

    async def record_success(self) -> None:
        self.successes += 1

    async def record_failure(self) -> None:
        self.failures += 1


class FakeCache:
    def __init__(self) -> None:
        self.data: dict[str, tuple[list[Edition], int]] = {}

    async def get(self, key: str) -> list[Edition] | None:
        hit = self.data.get(key)
        return hit[0] if hit else None

    async def set(self, key: str, editions: Sequence[Edition], ttl_s: int) -> None:
        self.data[key] = (list(editions), ttl_s)


class FakeEditions:
    def __init__(self) -> None:
        self.ids: dict[tuple[str, str], uuid.UUID] = {}

    async def upsert(self, candidates: Sequence[EditionCandidate]) -> list[Edition]:
        result = []
        for c in candidates:
            edition_id = self.ids.setdefault((c.source, c.source_id), uuid.uuid4())
            result.append(
                Edition(
                    id=edition_id,
                    title=c.title,
                    authors=c.authors,
                    isbn13=c.isbn13,
                    language=c.language,
                    page_count=c.page_count,
                    cover_url=c.cover_url,
                    genres=c.genres,
                )
            )
        return result

    async def get(self, edition_id: uuid.UUID) -> Edition | None:
        return None

    async def get_many(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
        return []
