"""Порти модуля catalog."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from babelshelf.modules.catalog.domain.model import Edition, EditionCandidate


class BibliographicSource(Protocol):
    """Зовнішнє джерело метаданих: Google Books або Open Library.

    ``search`` повертає кандидатів або порожній список (нічого не знайдено,
    або запит відхилено як некоректний — 4xx, крім 429). Тайм-аут, 429 і 5xx
    піднімають SourceUnavailableError: такі збої мають сенс повторювати.
    """

    name: str

    async def search(self, query: str, limit: int) -> list[EditionCandidate]: ...
    async def search_isbn(self, isbn13: str) -> list[EditionCandidate]: ...


class CircuitBreaker(Protocol):
    """Запобіжник для джерела (алгоритм 3, кроки 3 і 5; SRS-NFR-REL-04)."""

    async def allow_request(self) -> bool: ...
    async def record_success(self) -> None: ...
    async def record_failure(self) -> None: ...


class SearchCache(Protocol):
    async def get(self, key: str) -> list[Edition] | None: ...
    async def set(self, key: str, editions: Sequence[Edition], ttl_s: int) -> None: ...


class EditionRepository(Protocol):
    async def upsert(self, candidates: Sequence[EditionCandidate]) -> list[Edition]:
        """Зберегти кандидатів у catalog.editions і повернути їх з нашими ідентифікаторами."""
        ...

    async def get(self, edition_id: uuid.UUID) -> Edition | None: ...
    async def get_many(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]: ...
