"""Записи бібліотеки в PostgreSQL (схема ``library``)."""

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.ext.asyncio import AsyncConnection

from babelshelf.modules.library.domain.model import EntryStatus, LibraryEntry
from babelshelf.shared.database import ModuleUnitOfWork
from babelshelf.shared.outbox import SqlOutbox

metadata = sa.MetaData(schema="library")

entries = sa.Table(
    "library_entries",
    metadata,
    sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("user_id", pg.UUID(as_uuid=True)),
    sa.Column("edition_id", pg.UUID(as_uuid=True)),
    sa.Column(
        "status",
        pg.ENUM(
            EntryStatus,
            name="entry_status",
            schema="library",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.Column("version", sa.Integer),
    sa.Column("finished_at", sa.DateTime(timezone=True)),
    sa.Column("added_at", sa.DateTime(timezone=True)),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
)


def _to_entry(row: Any) -> LibraryEntry:
    return LibraryEntry(
        id=row.id,
        user_id=row.user_id,
        edition_id=row.edition_id,
        status=EntryStatus(row.status),
        version=row.version,
        finished_at=row.finished_at,
        added_at=row.added_at,
        updated_at=row.updated_at,
    )


class SqlLibraryEntryRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def add(self, entry: LibraryEntry) -> bool:
        stmt = (
            pg.insert(entries)
            .values(
                id=entry.id,
                user_id=entry.user_id,
                edition_id=entry.edition_id,
                status=entry.status,
                version=entry.version,
                finished_at=entry.finished_at,
                added_at=entry.added_at,
                updated_at=entry.updated_at,
            )
            .on_conflict_do_nothing(index_elements=[entries.c.user_id, entries.c.edition_id])
            .returning(entries.c.id)
        )
        return (await self._conn.execute(stmt)).first() is not None

    async def get(
        self, owner_id: uuid.UUID, entry_id: uuid.UUID, *, for_update: bool = False
    ) -> LibraryEntry | None:
        stmt = sa.select(entries).where(entries.c.user_id == owner_id, entries.c.id == entry_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = (await self._conn.execute(stmt)).first()
        return _to_entry(row) if row else None

    async def save(self, entry: LibraryEntry, expected_version: int) -> bool:
        stmt = (
            sa.update(entries)
            .where(
                entries.c.user_id == entry.user_id,
                entries.c.id == entry.id,
                entries.c.version == expected_version,
            )
            .values(
                status=entry.status,
                version=entry.version,
                finished_at=entry.finished_at,
                updated_at=entry.updated_at,
            )
            .returning(entries.c.id)
        )
        return (await self._conn.execute(stmt)).first() is not None

    async def page(
        self, owner_id: uuid.UUID, status: EntryStatus | None, limit: int, offset: int
    ) -> tuple[list[LibraryEntry], int]:
        condition = entries.c.user_id == owner_id
        if status is not None:
            condition = sa.and_(condition, entries.c.status == status)
        total = await self._conn.scalar(
            sa.select(sa.func.count()).select_from(entries).where(condition)
        )
        rows = await self._conn.execute(
            sa.select(entries)
            .where(condition)
            .order_by(entries.c.updated_at.desc(), entries.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return [_to_entry(row) for row in rows], int(total or 0)

    async def count_finished(self, owner_id: uuid.UUID, start: datetime, end: datetime) -> int:
        count = await self._conn.scalar(
            sa.select(sa.func.count())
            .select_from(entries)
            .where(
                entries.c.user_id == owner_id,
                entries.c.status == EntryStatus.FINISHED,
                entries.c.finished_at >= start,
                entries.c.finished_at < end,
            )
        )
        return int(count or 0)


class SqlLibraryUnitOfWork(ModuleUnitOfWork):
    entries: SqlLibraryEntryRepository
    outbox: SqlOutbox

    def _bind(self, conn: AsyncConnection) -> None:
        self.entries = SqlLibraryEntryRepository(conn)
        self.outbox = SqlOutbox(conn)
