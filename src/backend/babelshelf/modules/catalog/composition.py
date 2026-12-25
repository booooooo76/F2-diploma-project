"""Збирання модуля catalog з адаптерів."""

from dataclasses import dataclass

import httpx2
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from babelshelf.config import Settings
from babelshelf.modules.catalog.adapters.redis import RedisCircuitBreaker, RedisSearchCache
from babelshelf.modules.catalog.adapters.sources import (
    GoogleBooksSource,
    OpenLibrarySource,
    create_http_client,
)
from babelshelf.modules.catalog.adapters.sql import SqlEditionRepository
from babelshelf.modules.catalog.application.search import CatalogService
from babelshelf.shared.database import ModuleDatabase


@dataclass(frozen=True)
class CatalogModule:
    service: CatalogService
    http: httpx2.AsyncClient

    async def aclose(self) -> None:
        await self.http.aclose()


def build_catalog(settings: Settings, engine: AsyncEngine, redis: "Redis") -> CatalogModule:
    http = create_http_client()
    api_key = settings.google_books_api_key
    service = CatalogService(
        primary=GoogleBooksSource(http, api_key.get_secret_value() if api_key else None),
        fallback=OpenLibrarySource(http),
        breaker=RedisCircuitBreaker(redis, "google_books"),
        cache=RedisSearchCache(redis),
        editions=SqlEditionRepository(ModuleDatabase(engine, "catalog")),
    )
    return CatalogModule(service=service, http=http)
