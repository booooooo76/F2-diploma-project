"""Сценарії модуля library: додати видання, змінити статус, переглянути бібліотеку.

Вимоги: SRS-FUN-08, SRS-FUN-09. Події — docs/events.md, розділ 3.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from babelshelf.modules.catalog.api import Edition
from babelshelf.modules.identity.api import CurrentUser
from babelshelf.modules.library.application.ports import (
    EditionCatalog,
    LibraryTransaction,
    UnitOfWorkFactory,
)
from babelshelf.modules.library.domain.errors import (
    EditionAlreadyInLibraryError,
    EntryNotFoundError,
    UnknownEditionError,
    VersionConflictError,
)
from babelshelf.modules.library.domain.model import EntryStatus, LibraryEntry
from babelshelf.shared.ids import uuid7
from babelshelf.shared.outbox import DomainEvent, EventType


@dataclass(frozen=True)
class EntryWithEdition:
    entry: LibraryEntry
    edition: Edition


@dataclass(frozen=True)
class EntryPage:
    items: list[EntryWithEdition]
    total: int


def _utcnow() -> datetime:
    return datetime.now(UTC)


class LibraryService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        catalog: EditionCatalog,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._uow = uow
        self._catalog = catalog
        self._clock = clock

    # --- SRS-FUN-08 -------------------------------------------------------------------

    async def add(
        self, user: CurrentUser, edition_id: uuid.UUID, status: EntryStatus
    ) -> EntryWithEdition:
        edition = await self._edition(edition_id)
        now = self._clock()
        entry = LibraryEntry(
            id=uuid7(),
            user_id=user.id,
            edition_id=edition_id,
            status=status,
            version=1,
            # Додане одразу як прочитане — книга, завершена до початку користування.
            finished_at=None,
            added_at=now,
            updated_at=now,
        )
        async with self._uow() as uow:
            if not await uow.entries.add(entry):
                raise EditionAlreadyInLibraryError(edition_id)
            await uow.outbox.add(
                _event(user, entry, now, EventType.LIBRARY_ENTRY_ADDED, {"status": status.value})
            )
            await uow.commit()
        return EntryWithEdition(entry, edition)

    # --- SRS-FUN-09 -------------------------------------------------------------------

    async def change_status(
        self, user: CurrentUser, entry_id: uuid.UUID, status: EntryStatus, expected_version: int
    ) -> EntryWithEdition:
        async with self._uow() as uow:
            current = await uow.entries.get(user.id, entry_id)
        if current is None:
            raise EntryNotFoundError(entry_id)
        if current.version != expected_version:
            raise VersionConflictError(entry_id)
        # Каталог читається між транзакціями: тримати одне з’єднання і чекати на друге
        # не можна — за навантаження запити заблокували б один одного в черзі до пулу.
        edition = await self._edition(current.edition_id)

        now = self._clock()
        changed = current.with_status(status, now)
        if changed is current:
            return EntryWithEdition(current, edition)

        async with self._uow() as uow:
            # Умова на версію гарантує, що між двома транзакціями запис не змінили.
            if not await uow.entries.save(changed, expected_version):
                raise VersionConflictError(entry_id)
            await uow.outbox.add(_status_changed(user, current, changed, now))
            if changed.finished_at != current.finished_at:
                await uow.outbox.add(
                    _event(
                        user,
                        changed,
                        now,
                        EventType.LIBRARY_ENTRY_FINISHED,
                        {"genre_ids": edition.genre_ids, "page_count": edition.page_count},
                    )
                )
            await uow.commit()
        return EntryWithEdition(changed, edition)

    # --- Для інших модулів (фасад api.py) ----------------------------------------------

    async def get(self, user_id: uuid.UUID, entry_id: uuid.UUID) -> LibraryEntry | None:
        async with self._uow() as uow:
            return await uow.entries.get(user_id, entry_id)

    async def start_reading(
        self, tx: LibraryTransaction, user: CurrentUser, entry_id: uuid.UUID, now: datetime
    ) -> None:
        """Перевести запланований запис у «читаю» (UC-02, AF-02C).

        Рядок блокується, тому з двох одночасних перших сесій подію запише лише одна.
        """
        current = await tx.entries.get(user.id, entry_id, for_update=True)
        if current is None or current.status is not EntryStatus.PLANNED:
            return
        changed = current.with_status(EntryStatus.READING, now)
        await tx.entries.save(changed, current.version)
        await tx.outbox.add(_status_changed(user, current, changed, now))

    async def count_finished(self, user_id: uuid.UUID, start: datetime, end: datetime) -> int:
        async with self._uow() as uow:
            return await uow.entries.count_finished(user_id, start, end)

    # --- Перегляд ---------------------------------------------------------------------

    async def page(
        self, user_id: uuid.UUID, status: EntryStatus | None, page: int, limit: int
    ) -> EntryPage:
        async with self._uow() as uow:
            entries, total = await uow.entries.page(user_id, status, limit, (page - 1) * limit)
        found = await self._catalog.get_editions([e.edition_id for e in entries])
        editions = {edition.id: edition for edition in found}
        return EntryPage([EntryWithEdition(e, editions[e.edition_id]) for e in entries], total)

    async def _edition(self, edition_id: uuid.UUID) -> Edition:
        found = await self._catalog.get_editions([edition_id])
        if not found:
            raise UnknownEditionError(edition_id)
        return found[0]


def _status_changed(
    user: CurrentUser, before: LibraryEntry, after: LibraryEntry, now: datetime
) -> DomainEvent:
    return _event(
        user,
        after,
        now,
        EventType.LIBRARY_ENTRY_STATUS_CHANGED,
        {"from_status": before.status.value, "to_status": after.status.value},
    )


def _event(
    user: CurrentUser,
    entry: LibraryEntry,
    now: datetime,
    event_type: EventType,
    data: Mapping[str, Any],
) -> DomainEvent:
    return DomainEvent(
        type=event_type,
        aggregate_type="library_entry",
        aggregate_id=entry.id,
        user_id=user.id,
        occurred_at=now,
        local_date=user.local_date(now),
        timezone=user.timezone,
        data={"edition_id": str(entry.edition_id), **data},
    )
