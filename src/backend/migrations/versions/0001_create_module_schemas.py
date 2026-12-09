"""Створити схеми PostgreSQL модулів і спільну схему messaging.

Кожен модуль володіє власною схемою (розділ 2.1.1); схема ``messaging``
зберігатиме таблицю ``outbox_events`` (Transactional Outbox).

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMAS = (
    "identity",
    "catalog",
    "library",
    "scanner",
    "reading",
    "notes",
    "gamification",
    "messaging",
)


def upgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')


def downgrade() -> None:
    for schema in reversed(SCHEMAS):
        op.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
