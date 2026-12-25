"""Збирання модуля reading з адаптерів."""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from babelshelf.modules.library.api import LibraryFacade
from babelshelf.modules.reading.adapters.sql import SqlReadingUnitOfWork
from babelshelf.modules.reading.application.ports import EditionCatalog
from babelshelf.modules.reading.application.services import ReadingService
from babelshelf.shared.database import ModuleDatabase
from babelshelf.shared.idempotency import IdempotencyGuard


@dataclass(frozen=True)
class ReadingModule:
    service: ReadingService
    idempotency: IdempotencyGuard


def build_reading(
    engine: AsyncEngine, redis: "Redis", library: LibraryFacade, catalog: EditionCatalog
) -> ReadingModule:
    database = ModuleDatabase(engine, "reading")
    return ReadingModule(
        service=ReadingService(
            uow=lambda: SqlReadingUnitOfWork(database, library), library=library, catalog=catalog
        ),
        idempotency=IdempotencyGuard(redis),
    )
