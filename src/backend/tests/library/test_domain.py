"""Правила зміни статусу запису бібліотеки без бази даних (docs/events.md, розділ 3)."""

import uuid
from datetime import UTC, date, datetime, timedelta

from babelshelf.modules.identity.api import CurrentUser, Role
from babelshelf.modules.library.domain.model import EntryStatus, LibraryEntry

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
LATER = NOW + timedelta(days=1)


def entry(status: EntryStatus, finished_at: datetime | None = None) -> LibraryEntry:
    return LibraryEntry(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        edition_id=uuid.uuid4(),
        status=status,
        version=1,
        finished_at=finished_at,
        added_at=NOW,
        updated_at=NOW,
    )


def test_first_finish_sets_finished_at_and_bumps_version() -> None:
    changed = entry(EntryStatus.READING).with_status(EntryStatus.FINISHED, LATER)

    assert changed.finished_at == LATER
    assert changed.version == 2


def test_repeated_finish_keeps_first_finish_time() -> None:
    reread = entry(EntryStatus.READING, finished_at=NOW)

    assert reread.with_status(EntryStatus.FINISHED, LATER).finished_at == NOW


def test_same_status_changes_nothing() -> None:
    current = entry(EntryStatus.PLANNED)

    assert current.with_status(EntryStatus.PLANNED, LATER) is current


def test_local_date_uses_user_timezone() -> None:
    """О 23:30 UTC у Києві вже наступний день — він і зараховується до серії."""
    late_evening = datetime(2026, 12, 24, 23, 30, tzinfo=UTC)

    def user(timezone: str) -> CurrentUser:
        return CurrentUser(id=uuid.uuid4(), role=Role.READER, timezone=timezone)

    assert user("Europe/Kyiv").local_date(late_evening) == date(2026, 12, 25)
    assert user("America/New_York").local_date(late_evening) == date(2026, 12, 24)
