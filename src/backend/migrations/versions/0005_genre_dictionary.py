"""Фіксований довідник жанрів замість довільних категорій джерел (docs/events.md).

Старі зв’язки видання з категоріями вилучаються: вони відновлюються під час
наступного пошуку цього видання. Подій із номерами жанрів ще не існує.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Копія довідника на момент міграції: міграція не повинна змінюватися разом із кодом.
GENRES = (
    (1, "fantasy", "Фентезі", "imagination"),
    (2, "science_fiction", "Наукова фантастика", "imagination"),
    (3, "horror", "Горор", "imagination"),
    (4, "general_fiction", "Художня проза", "stories"),
    (5, "detective", "Детектив і трилер", "stories"),
    (6, "romance", "Романтична проза", "stories"),
    (7, "historical_fiction", "Історична проза", "stories"),
    (8, "children", "Дитяча література", "stories"),
    (9, "comics", "Комікси", "stories"),
    (10, "poetry_drama", "Поезія і драма", "stories"),
    (11, "science", "Наука і природа", "knowledge"),
    (12, "technology", "Технології", "knowledge"),
    (13, "history", "Історія", "knowledge"),
    (14, "biography", "Біографії та мемуари", "knowledge"),
    (15, "society", "Суспільство", "knowledge"),
    (16, "philosophy", "Філософія і релігія", "knowledge"),
    (17, "arts", "Мистецтво", "knowledge"),
    (18, "business", "Бізнес і економіка", "practice"),
    (19, "psychology", "Психологія і саморозвиток", "practice"),
    (20, "lifestyle", "Побут і здоров’я", "practice"),
)


def upgrade() -> None:
    op.execute("DELETE FROM catalog.edition_genres")
    op.execute("DELETE FROM catalog.genres")
    op.execute("ALTER TABLE catalog.genres ALTER COLUMN id DROP IDENTITY")
    op.execute(
        "ALTER TABLE catalog.genres "
        "ADD COLUMN code varchar(32) NOT NULL UNIQUE, "
        "ADD COLUMN branch varchar(32) NOT NULL"
    )
    table = sa.table(
        "genres",
        sa.column("id", sa.SmallInteger),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("branch", sa.String),
        schema="catalog",
    )
    op.bulk_insert(
        table,
        [{"id": i, "code": code, "name": name, "branch": br} for i, code, name, br in GENRES],
    )
    # Довідник змінюють лише міграції.
    op.execute("REVOKE INSERT, UPDATE, DELETE ON catalog.genres FROM babelshelf_catalog")


def downgrade() -> None:
    op.execute("GRANT INSERT, UPDATE, DELETE ON catalog.genres TO babelshelf_catalog")
    op.execute("DELETE FROM catalog.edition_genres")
    op.execute("DELETE FROM catalog.genres")
    op.execute("ALTER TABLE catalog.genres DROP COLUMN code, DROP COLUMN branch")
    op.execute("ALTER TABLE catalog.genres ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY")
