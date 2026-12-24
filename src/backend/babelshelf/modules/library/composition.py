"""Збирання модуля library з адаптерів."""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from babelshelf.modules.library.adapters.sql import SqlLibraryUnitOfWork
from babelshelf.modules.library.application.ports import EditionCatalog
from babelshelf.modules.library.application.services import LibraryService
from babelshelf.shared.database import ModuleDatabase
from babelshelf.shared.idempotency import IdempotencyGuard


@dataclass(frozen=True)
class LibraryModule:
    service: LibraryService
    idempotency: IdempotencyGuard


def build_library(engine: AsyncEngine, redis: "Redis", catalog: EditionCatalog) -> LibraryModule:
    database = ModuleDatabase(engine, "library")
    return LibraryModule(
        service=LibraryService(uow=lambda: SqlLibraryUnitOfWork(database), catalog=catalog),
        idempotency=IdempotencyGuard(redis),
    )
