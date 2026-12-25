"""Порти модуля library."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self

from babelshelf.modules.catalog.api import Edition
from babelshelf.modules.library.domain.model import EntryStatus, LibraryEntry
from babelshelf.shared.outbox import DomainEvent


class EditionCatalog(Protocol):
    """Каталог видань; реалізація — фасад модуля catalog."""

    async def get_editions(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]: ...


class LibraryEntryRepository(Protocol):
    """Кожен метод приймає ``owner_id``: чужий запис недосяжний за побудовою (2.4.3)."""

    async def add(self, entry: LibraryEntry) -> bool:
        """False, якщо видання вже є в бібліотеці користувача."""
        ...

    async def get(
        self, owner_id: uuid.UUID, entry_id: uuid.UUID, *, for_update: bool = False
    ) -> LibraryEntry | None:
        """``for_update`` блокує рядок до кінця транзакції."""
        ...

    async def save(self, entry: LibraryEntry, expected_version: int) -> bool:
        """False, якщо версія в базі вже інша."""
        ...

    async def page(
        self, owner_id: uuid.UUID, status: EntryStatus | None, limit: int, offset: int
    ) -> tuple[list[LibraryEntry], int]: ...
    async def count_finished(self, owner_id: uuid.UUID, start: datetime, end: datetime) -> int:
        """Кількість записів зі статусом ``finished``, завершених у проміжку [start, end)."""
        ...


class Outbox(Protocol):
    async def add(self, event: DomainEvent) -> None: ...


class LibraryTransaction(Protocol):
    """Дані модуля у відкритій транзакції."""

    @property
    def entries(self) -> LibraryEntryRepository: ...
    @property
    def outbox(self) -> Outbox: ...


class LibraryUnitOfWork(LibraryTransaction, Protocol):
    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> LibraryUnitOfWork: ...
