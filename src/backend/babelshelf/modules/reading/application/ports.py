"""Порти модуля reading."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from types import TracebackType
from typing import Protocol, Self

from babelshelf.modules.catalog.api import Edition
from babelshelf.modules.identity.api import CurrentUser
from babelshelf.modules.library.api import LibraryEntry
from babelshelf.modules.reading.domain.model import ReadingSession
from babelshelf.shared.outbox import DomainEvent


class EditionCatalog(Protocol):
    """Каталог видань; реалізація — фасад модуля catalog."""

    async def get_editions(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]: ...


class Library(Protocol):
    """Бібліотека користувача; реалізація — фасад модуля library."""

    async def get_entry(self, user_id: uuid.UUID, entry_id: uuid.UUID) -> LibraryEntry | None: ...
    async def count_finished(self, user_id: uuid.UUID, start: datetime, end: datetime) -> int: ...


class ReadingSessionRepository(Protocol):
    async def add(self, session: ReadingSession, idempotency_key: uuid.UUID) -> ReadingSession:
        """Збережена сесія: ця або та, яку користувач уже зберіг із тим самим ключем."""
        ...

    async def totals(self, owner_id: uuid.UUID, first: date, last: date) -> tuple[int, int]:
        """Сторінки і хвилини за дні від ``first`` до ``last`` включно."""
        ...


class Outbox(Protocol):
    async def add(self, event: DomainEvent) -> None: ...


class ReadingUnitOfWork(Protocol):
    @property
    def sessions(self) -> ReadingSessionRepository: ...
    @property
    def outbox(self) -> Outbox: ...

    async def start_reading(self, user: CurrentUser, entry_id: uuid.UUID, now: datetime) -> None:
        """Перевести запланований запис бібліотеки у «читаю» в цій самій транзакції."""
        ...

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> ReadingUnitOfWork: ...
