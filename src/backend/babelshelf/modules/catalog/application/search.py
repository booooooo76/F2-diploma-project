"""Пошук видань — алгоритм 3 пояснювальної записки (підрозділ 2.3.3).

«Отримання метаданих видань з Circuit Breaker і резервним джерелом»;
вимоги SRS-FUN-07, SRS-FUN-14, SRS-NFR-REL-04, SRS-NFR-PERF-06.
Номери кроків у коментарях відповідають кроковим описам алгоритму.
"""

import asyncio
import hashlib
import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence

from babelshelf.modules.catalog.application.ports import (
    BibliographicSource,
    CircuitBreaker,
    EditionRepository,
    SearchCache,
)
from babelshelf.modules.catalog.domain.errors import (
    CatalogUnavailableError,
    EditionNotFoundError,
    SourceUnavailableError,
)
from babelshelf.modules.catalog.domain.model import (
    MIN_QUERY_LENGTH,
    Edition,
    EditionCandidate,
    normalize_query,
)

logger = logging.getLogger("babelshelf.catalog")

MAX_ATTEMPTS = 3
FIRST_BACKOFF_S = 0.5
CACHE_TTL_S = 7 * 24 * 3600
EMPTY_CACHE_TTL_S = 3600

Lookup = Callable[[BibliographicSource], Awaitable[list[EditionCandidate]]]


class CatalogService:
    def __init__(
        self,
        primary: BibliographicSource,
        fallback: BibliographicSource,
        breaker: CircuitBreaker,
        cache: SearchCache,
        editions: EditionRepository,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._breaker = breaker
        self._cache = cache
        self._editions = editions
        self._sleep = sleep

    async def search(self, query: str, limit: int) -> list[Edition]:
        normalized = normalize_query(query)
        # Крок 1: порожній або однолітерний запит не витрачає квоту зовнішніх API.
        if len(normalized) < MIN_QUERY_LENGTH:
            return []
        key = _cache_key(f"q:{normalized}:{limit}")
        return await self._lookup(key, lambda source: source.search(normalized, limit))

    async def search_isbn(self, isbn13: str) -> list[Edition]:
        key = _cache_key(f"isbn:{isbn13}")
        return await self._lookup(key, lambda source: source.search_isbn(isbn13))

    async def get(self, edition_id: uuid.UUID) -> Edition:
        edition = await self._editions.get(edition_id)
        if edition is None:
            raise EditionNotFoundError(edition_id)
        return edition

    async def get_many(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
        return await self._editions.get_many(edition_ids)

    async def _lookup(self, key: str, call: Lookup) -> list[Edition]:
        # Крок 2: кеш (влучання — p95 ≤ 100 мс, SRS-NFR-PERF-06).
        cached = await self._cache.get(key)
        if cached is not None:
            return cached

        # Кроки 3–5: основне джерело з повторами під наглядом Circuit Breaker.
        candidates: list[EditionCandidate] | None = None
        if await self._breaker.allow_request():
            candidates = await self._with_retries(self._primary, call)
            if candidates is None:
                await self._breaker.record_failure()
            else:
                await self._breaker.record_success()
        answered_by_primary = candidates is not None

        # Крок 6: резервне джерело — без повторів, одна спроба.
        if candidates is None:
            try:
                candidates = await call(self._fallback)
            except SourceUnavailableError:
                raise CatalogUnavailableError from None

        # Крок 7: власні ідентифікатори і кешування (порожній результат — на 1 год).
        # Уточнення алгоритму: порожню відповідь резервного джерела не кешуємо. Open Library
        # погано знає кириличні назви, і «нічого не знайдено» від нього не означає, що книги
        # немає: коли Google Books відновиться, запит має дійти до нього.
        editions = await self._editions.upsert(candidates) if candidates else []
        if editions:
            await self._cache.set(key, editions, CACHE_TTL_S)
        elif answered_by_primary:
            await self._cache.set(key, editions, EMPTY_CACHE_TTL_S)
        return editions

    async def _with_retries(
        self, source: BibliographicSource, call: Lookup
    ) -> list[EditionCandidate] | None:
        """До 3 спроб із затримками 0,5 с і 1 с; None — усі спроби невдалі."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return await call(source)
            except SourceUnavailableError as exc:
                logger.warning("%s attempt %d failed: %s", source.name, attempt, exc)
                if attempt < MAX_ATTEMPTS:
                    await self._sleep(FIRST_BACKOFF_S * 2 ** (attempt - 1))
        return None


def _cache_key(raw: str) -> str:
    # v2: з 0005 у кеші лежать коди довідника жанрів, а не категорії джерел.
    return "catalog:search:v2:" + hashlib.sha256(raw.encode()).hexdigest()
