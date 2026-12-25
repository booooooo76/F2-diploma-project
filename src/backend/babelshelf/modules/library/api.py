"""Публічний фасад модуля library.

Інші модулі імпортують з модуля library лише цей файл; контракт перевіряє
import-linter (``lint-imports``). Модуль reading дізнається з нього статус запису,
переводить запланований запис у «читаю» і рахує завершені видання.
"""

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncConnection

from babelshelf.modules.identity.api import CurrentUser
from babelshelf.modules.library.composition import LibraryModule
from babelshelf.modules.library.domain.model import EntryStatus, LibraryEntry

__all__ = ["EntryStatus", "LibraryEntry", "LibraryFacade"]


class LibraryFacade:
    def __init__(self, module: LibraryModule) -> None:
        self._module = module

    async def get_entry(self, user_id: uuid.UUID, entry_id: uuid.UUID) -> LibraryEntry | None:
        """None, якщо запису немає або він належить іншому користувачу."""
        return await self._module.service.get(user_id, entry_id)

    async def start_reading(
        self, conn: AsyncConnection, user: CurrentUser, entry_id: uuid.UUID, now: datetime
    ) -> None:
        """Перевести запланований запис у «читаю» в транзакції викликача."""
        async with self._module.joined(conn) as tx:
            await self._module.service.start_reading(tx, user, entry_id, now)

    async def count_finished(self, user_id: uuid.UUID, start: datetime, end: datetime) -> int:
        return await self._module.service.count_finished(user_id, start, end)
