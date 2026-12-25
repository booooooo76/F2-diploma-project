"""Сценарії модуля reading: зберегти сесію читання (UC-02) і порахувати статистику.

Вимоги: SRS-FUN-15, SRS-FUN-16. Подія — docs/events.md, розділи 2 і 4.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from babelshelf.modules.identity.api import CurrentUser
from babelshelf.modules.library.api import EntryStatus
from babelshelf.modules.reading.application.ports import (
    EditionCatalog,
    Library,
    UnitOfWorkFactory,
)
from babelshelf.modules.reading.domain.errors import BookNotBeingReadError, EntryNotFoundError
from babelshelf.modules.reading.domain.model import (
    Period,
    ReadingSession,
    ReadingStats,
    SessionInput,
)
from babelshelf.shared.ids import uuid7
from babelshelf.shared.outbox import DomainEvent, EventType


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ReadingService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        library: Library,
        catalog: EditionCatalog,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._uow = uow
        self._library = library
        self._catalog = catalog
        self._clock = clock

    # --- SRS-FUN-15 -------------------------------------------------------------------

    async def log_session(
        self, user: CurrentUser, data: SessionInput, idempotency_key: uuid.UUID
    ) -> ReadingSession:
        # Крок 3 UC-02: дані інших модулів читаються до початку транзакції.
        entry = await self._library.get_entry(user.id, data.library_entry_id)
        if entry is None:
            raise EntryNotFoundError(data.library_entry_id)
        [edition] = await self._catalog.get_editions([entry.edition_id])
        now = self._clock()
        data.check(user.local_date(now), edition.page_count)

        session = ReadingSession(
            id=uuid7(),
            user_id=user.id,
            library_entry_id=entry.id,
            session_date=data.session_date,
            duration_min=data.duration_min,
            page_from=data.page_from,
            page_to=data.page_to,
            created_at=now,
        )
        # Крок 4: сесія, подія і, за потреби, статус книги — одна транзакція.
        async with self._uow() as uow:
            saved = await uow.sessions.add(session, idempotency_key)
            if saved.id != session.id:
                return saved  # повтор запиту: сесію і подію вже записано
            if entry.status not in (EntryStatus.PLANNED, EntryStatus.READING):
                raise BookNotBeingReadError(entry.id)
            if entry.status is EntryStatus.PLANNED:
                await uow.start_reading(user, entry.id, now)
            await uow.outbox.add(
                DomainEvent(
                    type=EventType.READING_SESSION_LOGGED,
                    aggregate_type="reading_session",
                    aggregate_id=session.id,
                    user_id=user.id,
                    occurred_at=now,
                    # Серію днів подовжує день читання, а не день, коли сесію внесли.
                    local_date=session.session_date,
                    timezone=user.timezone,
                    data={
                        "session_id": str(session.id),
                        "library_entry_id": str(entry.id),
                        "edition_id": str(entry.edition_id),
                        "pages": session.pages,
                        "duration_min": session.duration_min,
                        "genre_ids": edition.genre_ids,
                    },
                )
            )
            await uow.commit()
        return session

    # --- SRS-FUN-16 -------------------------------------------------------------------

    async def stats(self, user: CurrentUser, period: Period, day: date | None) -> ReadingStats:
        first, last = period.bounds(day or user.local_date(self._clock()))
        async with self._uow() as uow:
            pages, minutes = await uow.sessions.totals(user.id, first, last)
        finished = await self._library.count_finished(
            user.id, _midnight(user, first), _midnight(user, last + timedelta(days=1))
        )
        return ReadingStats(period, first, last, pages, minutes, finished)


def _midnight(user: CurrentUser, day: date) -> datetime:
    """Початок дня за годинником користувача: момент завершення книги зберігається в UTC."""
    return datetime.combine(day, time.min, ZoneInfo(user.timezone))
