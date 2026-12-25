"""Записи бібліотеки і журнал доменних подій (підрозділ 2.7.4, docs/events.md).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EVENT_PRODUCERS = ("library", "scanner", "reading", "notes")


def upgrade() -> None:
    op.execute(
        "CREATE TYPE library.entry_status AS ENUM ('planned', 'reading', 'finished', 'abandoned')"
    )
    # user_id і edition_id — логічні зовнішні ключі: таблиці інших модулів не
    # зв’язуються обмеженнями СУБД, існування видання перевіряє фасад catalog.
    op.execute(
        """
        CREATE TABLE library.library_entries (
            id          uuid PRIMARY KEY,
            user_id     uuid NOT NULL,
            edition_id  uuid NOT NULL,
            status      library.entry_status NOT NULL,
            version     integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            finished_at timestamptz,
            added_at    timestamptz NOT NULL,
            updated_at  timestamptz NOT NULL,
            CONSTRAINT library_entries_owner_uq UNIQUE (user_id, id),
            CONSTRAINT library_entries_edition_uq UNIQUE (user_id, edition_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX library_entries_status_idx ON library.library_entries (user_id, status)"
    )

    op.execute(
        "CREATE TYPE messaging.event_type AS ENUM ("
        "'library_entry_added', 'library_entry_status_changed', 'library_entry_finished', "
        "'reading_session_logged', 'note_created', 'scan_completed')"
    )
    op.execute(
        """
        CREATE TABLE messaging.outbox_events (
            id              uuid PRIMARY KEY,
            aggregate_type  varchar(32) NOT NULL,
            aggregate_id    uuid NOT NULL,
            user_id         uuid NOT NULL,
            event_type      messaging.event_type NOT NULL,
            schema_version  smallint NOT NULL DEFAULT 1,
            payload         jsonb NOT NULL CHECK (payload ?& array['local_date', 'timezone']),
            occurred_at     timestamptz NOT NULL,
            published_at    timestamptz
        )
        """
    )
    op.execute(
        "CREATE INDEX outbox_unpublished_idx ON messaging.outbox_events (occurred_at) "
        "WHERE published_at IS NULL"
    )
    op.execute("CREATE INDEX outbox_user_idx ON messaging.outbox_events (user_id, occurred_at)")
    # Модулі-джерела лише додають події: змінити чи прочитати журнал вони не можуть.
    for module in EVENT_PRODUCERS:
        op.execute(f"GRANT INSERT ON messaging.outbox_events TO babelshelf_{module}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS messaging.outbox_events")
    op.execute("DROP TYPE IF EXISTS messaging.event_type")
    op.execute("DROP TABLE IF EXISTS library.library_entries")
    op.execute("DROP TYPE IF EXISTS library.entry_status")
