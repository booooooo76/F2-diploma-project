"""Ролі СУБД модулів: кожен модуль бачить лише власну схему (підрозділ 2.1.1).

Ролі мають атрибут NOLOGIN: під ними не входять, їх вмикає застосунок на час
транзакції (``babelshelf/shared/database.py``). Ролі спільні для всього сервера
PostgreSQL, а права — окремі для кожної бази, тому downgrade забирає лише права.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODULES = ("identity", "catalog", "library", "scanner", "reading", "notes", "gamification")
EVENT_PRODUCERS = ("library", "scanner", "reading", "notes")


def upgrade() -> None:
    for module in MODULES:
        role = f"babelshelf_{module}"
        op.execute(
            f"""
            DO $$ BEGIN
                CREATE ROLE {role} NOLOGIN;
            EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
            END $$
            """
        )
        op.execute(f"GRANT {role} TO CURRENT_USER")
        op.execute(f"GRANT USAGE ON SCHEMA {module} TO {role}")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {module} TO {role}"
        )
        # Таблиці, які створять наступні міграції, отримають ті самі права автоматично.
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {module} "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
        )
    for module in EVENT_PRODUCERS:
        op.execute(f"GRANT USAGE ON SCHEMA messaging TO babelshelf_{module}")


def downgrade() -> None:
    for module in MODULES:
        # Ролі нічим не володіють, тому DROP OWNED лише відкликає їхні права в цій базі.
        op.execute(f"DROP OWNED BY babelshelf_{module}")
