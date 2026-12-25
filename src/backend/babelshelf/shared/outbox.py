"""Transactional Outbox: доменна подія записується в тій самій транзакції, що й дані.

Або зберігаються обидва записи, або жодного, тому подія не загубиться між базою
і Kafka (SRS-NFR-REL-02, ADR-001). Публікацію в Kafka виконуватиме ретранслятор
(етап 6). Склад подій визначає docs/events.md.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.ext.asyncio import AsyncConnection

from babelshelf.shared.ids import uuid7


class EventType(StrEnum):
    LIBRARY_ENTRY_ADDED = "library_entry_added"
    LIBRARY_ENTRY_STATUS_CHANGED = "library_entry_status_changed"
    LIBRARY_ENTRY_FINISHED = "library_entry_finished"
    READING_SESSION_LOGGED = "reading_session_logged"
    NOTE_CREATED = "note_created"
    SCAN_COMPLETED = "scan_completed"


@dataclass(frozen=True)
class DomainEvent:
    type: EventType
    aggregate_type: str
    aggregate_id: uuid.UUID
    user_id: uuid.UUID
    occurred_at: datetime
    local_date: date
    """День події в часовому поясі користувача: за ним рахуються серії та денні ліміти."""
    timezone: str
    data: Mapping[str, Any]


_outbox = sa.table(
    "outbox_events",
    sa.column("id", pg.UUID(as_uuid=True)),
    sa.column("aggregate_type", sa.String),
    sa.column("aggregate_id", pg.UUID(as_uuid=True)),
    sa.column("user_id", pg.UUID(as_uuid=True)),
    sa.column(
        "event_type",
        pg.ENUM(
            EventType,
            name="event_type",
            schema="messaging",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.column("schema_version", sa.SmallInteger),
    sa.column("payload", pg.JSONB),
    sa.column("occurred_at", sa.DateTime(timezone=True)),
    schema="messaging",
)

SCHEMA_VERSION = 1


class SqlOutbox:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def add(self, event: DomainEvent) -> None:
        await self._conn.execute(
            sa.insert(_outbox).values(
                id=uuid7(),
                aggregate_type=event.aggregate_type,
                aggregate_id=event.aggregate_id,
                user_id=event.user_id,
                event_type=event.type,
                schema_version=SCHEMA_VERSION,
                payload={
                    **event.data,
                    "local_date": event.local_date.isoformat(),
                    "timezone": event.timezone,
                },
                occurred_at=event.occurred_at,
            )
        )
