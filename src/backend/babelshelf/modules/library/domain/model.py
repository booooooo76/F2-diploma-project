"""Запис особистої бібліотеки (docs/events.md, розділ 3)."""

import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum


class EntryStatus(StrEnum):
    PLANNED = "planned"
    READING = "reading"
    FINISHED = "finished"
    ABANDONED = "abandoned"
    """«Цвинтар непрочитаного» — список записів із цим статусом."""


@dataclass(frozen=True)
class LibraryEntry:
    id: uuid.UUID
    user_id: uuid.UUID
    edition_id: uuid.UUID
    status: EntryStatus
    version: int
    finished_at: datetime | None
    added_at: datetime
    updated_at: datetime

    def with_status(self, status: EntryStatus, now: datetime) -> "LibraryEntry":
        """Новий стан запису; той самий об’єкт, якщо статус не змінився.

        ``finished_at`` фіксує перше завершення і далі не змінюється, тому за
        перемикання статусів туди-назад досвід не нараховується повторно.
        """
        if status == self.status:
            return self
        finished_at = self.finished_at
        if status is EntryStatus.FINISHED and finished_at is None:
            finished_at = now
        return replace(
            self,
            status=status,
            version=self.version + 1,
            finished_at=finished_at,
            updated_at=now,
        )
