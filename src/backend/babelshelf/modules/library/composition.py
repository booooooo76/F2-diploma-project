"""Збирання модуля library з адаптерів."""

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from babelshelf.modules.library.adapters.sql import SqlLibraryUnitOfWork
from babelshelf.modules.library.application.ports import EditionCatalog, LibraryTransaction
from babelshelf.modules.library.application.services import LibraryService
from babelshelf.shared.database import ModuleDatabase
from babelshelf.shared.idempotency import IdempotencyGuard


@dataclass(frozen=True)
class LibraryModule:
    service: LibraryService
    idempotency: IdempotencyGuard
    database: ModuleDatabase

    def joined(self, conn: AsyncConnection) -> AbstractAsyncContextManager[LibraryTransaction]:
        """Таблиці модуля в транзакції, яку відкрив інший модуль."""
        return SqlLibraryUnitOfWork.joined(self.database, conn)


def build_library(engine: AsyncEngine, redis: "Redis", catalog: EditionCatalog) -> LibraryModule:
    database = ModuleDatabase(engine, "library")
    return LibraryModule(
        service=LibraryService(uow=lambda: SqlLibraryUnitOfWork(database), catalog=catalog),
        idempotency=IdempotencyGuard(redis),
        database=database,
    )
