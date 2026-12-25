"""Сесії читання (підрозділ 2.7.4).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # library_entry_id — логічний зовнішній ключ: власника запису перевіряє фасад library.
    # Ключ ідемпотентності зберігається і тут, а не лише в Redis: сесія не має природного
    # унікального ключа, тому без Redis повтор запиту зарахував би сторінки двічі.
    op.execute(
        """
        CREATE TABLE reading.reading_sessions (
            id               uuid PRIMARY KEY,
            user_id          uuid NOT NULL,
            library_entry_id uuid NOT NULL,
            idempotency_key  uuid NOT NULL,
            session_date     date NOT NULL,
            duration_min     smallint NOT NULL CHECK (duration_min BETWEEN 1 AND 1440),
            page_from        integer NOT NULL CHECK (page_from >= 1),
            page_to          integer NOT NULL,
            created_at       timestamptz NOT NULL,
            CONSTRAINT reading_sessions_pages_ck CHECK (page_to >= page_from),
            CONSTRAINT reading_sessions_key_uq UNIQUE (user_id, idempotency_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX reading_sessions_stats_idx "
        "ON reading.reading_sessions (user_id, session_date DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reading.reading_sessions")
