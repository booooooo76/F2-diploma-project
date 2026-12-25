"""Сесії читання в PostgreSQL (схема ``reading``)."""

import uuid
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.ext.asyncio import AsyncConnection

from babelshelf.modules.identity.api import CurrentUser
from babelshelf.modules.library.api import LibraryFacade
from babelshelf.modules.reading.domain.model import ReadingSession
from babelshelf.shared.database import ModuleDatabase, ModuleUnitOfWork
from babelshelf.shared.outbox import SqlOutbox

metadata = sa.MetaData(schema="reading")

sessions = sa.Table(
    "reading_sessions",
    metadata,
    sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("user_id", pg.UUID(as_uuid=True)),
    sa.Column("library_entry_id", pg.UUID(as_uuid=True)),
    sa.Column("idempotency_key", pg.UUID(as_uuid=True)),
    sa.Column("session_date", sa.Date),
    sa.Column("duration_min", sa.SmallInteger),
    sa.Column("page_from", sa.Integer),
    sa.Column("page_to", sa.Integer),
    sa.Column("created_at", sa.DateTime(timezone=True)),
)


def _to_session(row: Any) -> ReadingSession:
    return ReadingSession(
        id=row.id,
        user_id=row.user_id,
        library_entry_id=row.library_entry_id,
        session_date=row.session_date,
        duration_min=row.duration_min,
        page_from=row.page_from,
        page_to=row.page_to,
        created_at=row.created_at,
    )


class SqlReadingSessionRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def add(self, session: ReadingSession, idempotency_key: uuid.UUID) -> ReadingSession:
        stmt = (
            pg.insert(sessions)
            .values(
                id=session.id,
                user_id=session.user_id,
                library_entry_id=session.library_entry_id,
                idempotency_key=idempotency_key,
                session_date=session.session_date,
                duration_min=session.duration_min,
                page_from=session.page_from,
                page_to=session.page_to,
                created_at=session.created_at,
            )
            .on_conflict_do_nothing(index_elements=[sessions.c.user_id, sessions.c.idempotency_key])
            .returning(sessions.c.id)
        )
        if (await self._conn.execute(stmt)).first() is not None:
            return session
        existing = await self._conn.execute(
            sa.select(sessions).where(
                sessions.c.user_id == session.user_id,
                sessions.c.idempotency_key == idempotency_key,
            )
        )
        return _to_session(existing.one())

    async def totals(self, owner_id: uuid.UUID, first: date, last: date) -> tuple[int, int]:
        pages = sa.func.sum(sessions.c.page_to - sessions.c.page_from + 1)
        row = (
            await self._conn.execute(
                sa.select(
                    sa.func.coalesce(pages, 0),
                    sa.func.coalesce(sa.func.sum(sessions.c.duration_min), 0),
                ).where(
                    sessions.c.user_id == owner_id,
                    sessions.c.session_date.between(first, last),
                )
            )
        ).one()
        return int(row[0]), int(row[1])


class SqlReadingUnitOfWork(ModuleUnitOfWork):
    sessions: SqlReadingSessionRepository
    outbox: SqlOutbox

    def __init__(self, database: ModuleDatabase, library: LibraryFacade) -> None:
        super().__init__(database)
        self._library = library

    def _bind(self, conn: AsyncConnection) -> None:
        self._bound = conn
        self.sessions = SqlReadingSessionRepository(conn)
        self.outbox = SqlOutbox(conn)

    async def start_reading(self, user: CurrentUser, entry_id: uuid.UUID, now: datetime) -> None:
        await self._library.start_reading(self._bound, user, entry_id, now)
