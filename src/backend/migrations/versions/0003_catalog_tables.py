"""Таблиці модуля catalog: editions, genres, edition_genres.

Специфікація — підрозділи 2.7.1, 2.7.4, 2.7.5 пояснювальної записки.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # pg_trgm — нечіткий пошук за назвою у власному каталозі (індекс за триграмами).
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE TYPE catalog.edition_source AS ENUM ('google_books', 'open_library')")

    op.execute(
        """
        CREATE TABLE catalog.editions (
            id          uuid PRIMARY KEY,
            isbn13      char(13) CHECK (isbn13 ~ '^97[89][0-9]{10}$'),
            title       varchar(500) NOT NULL,
            authors     text[] NOT NULL DEFAULT '{}'
                        CHECK (coalesce(array_length(authors, 1), 0) <= 20),
            language    char(2),
            page_count  integer CHECK (page_count BETWEEN 1 AND 10000),
            cover_url   text,
            source      catalog.edition_source NOT NULL,
            source_id   varchar(64) NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT editions_source_uq UNIQUE (source, source_id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX editions_isbn13_uq ON catalog.editions (isbn13) "
        "WHERE isbn13 IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX editions_title_trgm ON catalog.editions USING gin (title gin_trgm_ops)"
    )

    op.execute(
        """
        CREATE TABLE catalog.genres (
            id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name  varchar(64) NOT NULL UNIQUE
        )
        """
    )
    op.execute(
        """
        CREATE TABLE catalog.edition_genres (
            edition_id  uuid NOT NULL REFERENCES catalog.editions (id) ON DELETE CASCADE,
            genre_id    smallint NOT NULL REFERENCES catalog.genres (id),
            PRIMARY KEY (edition_id, genre_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS catalog.edition_genres")
    op.execute("DROP TABLE IF EXISTS catalog.genres")
    op.execute("DROP TABLE IF EXISTS catalog.editions")
    op.execute("DROP TYPE IF EXISTS catalog.edition_source")
