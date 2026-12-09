"""Таблиці модуля identity: users, refresh_tokens, auth_events.

Специфікація — підрозділи 2.7.1, 2.7.4, 2.7.5 пояснювальної записки.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # citext — регістронезалежний текст: Reader@Mail.com і reader@mail.com — одна адреса.
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.execute("CREATE TYPE identity.user_role AS ENUM ('reader', 'admin')")
    op.execute("CREATE TYPE identity.message_tone AS ENUM ('classic', 'ironic')")
    op.execute(
        "CREATE TYPE identity.auth_event_type AS ENUM ("
        "'login_succeeded', 'login_failed', 'logout', 'refresh_reuse_detected', "
        "'account_deleted', 'xp_rule_changed', 'projection_rebuild_started')"
    )

    op.execute(
        """
        CREATE TABLE identity.users (
            id                  uuid PRIMARY KEY,
            email               citext NOT NULL CHECK (char_length(email) <= 254),
            password_hash       text NOT NULL,
            role                identity.user_role NOT NULL DEFAULT 'reader',
            tone                identity.message_tone NOT NULL DEFAULT 'classic',
            timezone            varchar(64) NOT NULL DEFAULT 'Europe/Kyiv',
            privacy_accepted_at timestamptz NOT NULL,
            created_at          timestamptz NOT NULL DEFAULT now(),
            updated_at          timestamptz NOT NULL DEFAULT now(),
            deleted_at          timestamptz
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX users_email_active_uq ON identity.users (email) "
        "WHERE deleted_at IS NULL"
    )

    op.execute(
        """
        CREATE TABLE identity.refresh_tokens (
            id          uuid PRIMARY KEY,
            user_id     uuid NOT NULL REFERENCES identity.users (id) ON DELETE CASCADE,
            family_id   uuid NOT NULL,
            token_hash  char(64) NOT NULL UNIQUE,
            expires_at  timestamptz NOT NULL,
            used_at     timestamptz,
            revoked_at  timestamptz,
            created_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX refresh_tokens_family_idx ON identity.refresh_tokens (family_id)")

    op.execute(
        """
        CREATE TABLE identity.auth_events (
            id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id         uuid REFERENCES identity.users (id) ON DELETE SET NULL,
            event_type      identity.auth_event_type NOT NULL,
            ip              inet,
            correlation_id  uuid,
            details         jsonb,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX auth_events_user_created_idx "
        "ON identity.auth_events (user_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX auth_events_created_brin ON identity.auth_events USING brin (created_at)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS identity.auth_events")
    op.execute("DROP TABLE IF EXISTS identity.refresh_tokens")
    op.execute("DROP TABLE IF EXISTS identity.users")
    op.execute("DROP TYPE IF EXISTS identity.auth_event_type")
    op.execute("DROP TYPE IF EXISTS identity.message_tone")
    op.execute("DROP TYPE IF EXISTS identity.user_role")
