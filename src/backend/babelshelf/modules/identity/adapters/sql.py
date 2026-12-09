"""Сховище модуля identity в PostgreSQL (схема ``identity``).

SQL формується засобами SQLAlchemy Core з параметрами, без конкатенації рядків
(захист від SQL-ін’єкцій, підрозділ 2.4.4). Таблиці описано вручну, а не через
ORM: модуль працює з власними dataclass-сутностями домену.
"""

import ipaddress
import uuid
from datetime import datetime
from types import TracebackType
from typing import Any, Self

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from babelshelf.modules.identity.application.ports import RequestMeta
from babelshelf.modules.identity.domain.model import (
    AuthEventType,
    RefreshTokenRecord,
    Role,
    Tone,
    User,
)

metadata = sa.MetaData(schema="identity")

users = sa.Table(
    "users",
    metadata,
    sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("email", pg.CITEXT),
    sa.Column("password_hash", sa.Text),
    sa.Column(
        "role",
        pg.ENUM(
            Role,
            name="user_role",
            schema="identity",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.Column(
        "tone",
        pg.ENUM(
            Tone,
            name="message_tone",
            schema="identity",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.Column("timezone", sa.String(64)),
    sa.Column("privacy_accepted_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
    sa.Column("deleted_at", sa.DateTime(timezone=True)),
)

refresh_tokens = sa.Table(
    "refresh_tokens",
    metadata,
    sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("user_id", pg.UUID(as_uuid=True)),
    sa.Column("family_id", pg.UUID(as_uuid=True)),
    sa.Column("token_hash", sa.CHAR(64)),
    sa.Column("expires_at", sa.DateTime(timezone=True)),
    sa.Column("used_at", sa.DateTime(timezone=True)),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True)),
)

auth_events = sa.Table(
    "auth_events",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("user_id", pg.UUID(as_uuid=True)),
    sa.Column(
        "event_type",
        pg.ENUM(
            AuthEventType,
            name="auth_event_type",
            schema="identity",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.Column("ip", pg.INET),
    sa.Column("correlation_id", pg.UUID(as_uuid=True)),
    sa.Column("details", pg.JSONB),
    sa.Column("created_at", sa.DateTime(timezone=True)),
)

_USER_COLUMNS = (
    users.c.id,
    users.c.email,
    users.c.password_hash,
    users.c.role,
    users.c.tone,
    users.c.timezone,
    users.c.created_at,
    users.c.deleted_at,
)


def _to_user(row: Any) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        role=Role(row.role),
        tone=Tone(row.tone),
        timezone=row.timezone,
        created_at=row.created_at,
        deleted_at=row.deleted_at,
    )


def _to_token(row: Any) -> RefreshTokenRecord:
    return RefreshTokenRecord(
        id=row.id,
        user_id=row.user_id,
        family_id=row.family_id,
        expires_at=row.expires_at,
        used_at=row.used_at,
        revoked_at=row.revoked_at,
    )


class SqlUserRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def get_by_email(self, email: str) -> User | None:
        row = (
            await self._conn.execute(
                sa.select(*_USER_COLUMNS).where(
                    users.c.email == email, users.c.deleted_at.is_(None)
                )
            )
        ).first()
        return _to_user(row) if row else None

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        row = (
            await self._conn.execute(sa.select(*_USER_COLUMNS).where(users.c.id == user_id))
        ).first()
        return _to_user(row) if row else None

    async def add(self, user: User, privacy_accepted_at: datetime) -> bool:
        # ON CONFLICT спирається на частковий унікальний індекс (email) WHERE deleted_at IS NULL:
        # дві одночасні реєстрації однієї адреси не створять двох облікових записів.
        stmt = (
            pg.insert(users)
            .values(
                id=user.id,
                email=user.email,
                password_hash=user.password_hash,
                role=user.role,
                tone=user.tone,
                timezone=user.timezone,
                privacy_accepted_at=privacy_accepted_at,
                created_at=user.created_at,
                updated_at=user.created_at,
            )
            .on_conflict_do_nothing(
                index_elements=[users.c.email], index_where=users.c.deleted_at.is_(None)
            )
            .returning(users.c.id)
        )
        return (await self._conn.execute(stmt)).first() is not None

    async def set_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        await self._conn.execute(
            sa.update(users)
            .where(users.c.id == user_id)
            .values(password_hash=password_hash, updated_at=sa.func.now())
        )

    async def update_profile(
        self, user_id: uuid.UUID, tone: Tone | None, timezone: str | None
    ) -> User | None:
        values: dict[str, Any] = {"updated_at": sa.func.now()}
        if tone is not None:
            values["tone"] = tone
        if timezone is not None:
            values["timezone"] = timezone
        row = (
            await self._conn.execute(
                sa.update(users)
                .where(users.c.id == user_id, users.c.deleted_at.is_(None))
                .values(**values)
                .returning(*_USER_COLUMNS)
            )
        ).first()
        return _to_user(row) if row else None


class SqlRefreshTokenRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def add(
        self,
        token_id: uuid.UUID,
        user_id: uuid.UUID,
        family_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> None:
        await self._conn.execute(
            sa.insert(refresh_tokens).values(
                id=token_id,
                user_id=user_id,
                family_id=family_id,
                token_hash=token_hash,
                expires_at=expires_at,
            )
        )

    async def consume(self, token_hash: str, now: datetime) -> RefreshTokenRecord | None:
        # Один UPDATE з умовою «ще не використаний»: якщо два запити прийдуть з одним
        # токеном одночасно, рядок оновить лише один із них — другий отримає None.
        row = (
            await self._conn.execute(
                sa.update(refresh_tokens)
                .where(
                    refresh_tokens.c.token_hash == token_hash,
                    refresh_tokens.c.used_at.is_(None),
                    refresh_tokens.c.revoked_at.is_(None),
                    refresh_tokens.c.expires_at > now,
                )
                .values(used_at=now)
                .returning(*refresh_tokens.c)
            )
        ).first()
        return _to_token(row) if row else None

    async def find(self, token_hash: str) -> RefreshTokenRecord | None:
        row = (
            await self._conn.execute(
                sa.select(refresh_tokens).where(refresh_tokens.c.token_hash == token_hash)
            )
        ).first()
        return _to_token(row) if row else None

    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        await self._conn.execute(
            sa.update(refresh_tokens)
            .where(refresh_tokens.c.family_id == family_id, refresh_tokens.c.revoked_at.is_(None))
            .values(revoked_at=now)
        )


class SqlAuthEventLog:
    """Журнал безпеки (SRS-NFR-SEC-10): лише тип події, користувач, IP, Correlation ID.

    Паролі, токени й значення cookie сюди не потрапляють за побудовою: їх немає
    серед параметрів методу.
    """

    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def record(
        self, event_type: AuthEventType, user_id: uuid.UUID | None, meta: RequestMeta
    ) -> None:
        await self._conn.execute(
            sa.insert(auth_events).values(
                user_id=user_id,
                event_type=event_type,
                ip=_valid_ip(meta.ip),
                correlation_id=meta.correlation_id,
            )
        )


def _valid_ip(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


class SqlIdentityUnitOfWork:
    """Unit of Work: одне з’єднання і одна транзакція на сценарій.

    Без виклику ``commit()`` усі зміни відкочуються під час виходу з ``async with``.
    """

    users: SqlUserRepository
    refresh_tokens: SqlRefreshTokenRepository
    auth_events: SqlAuthEventLog

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._conn: AsyncConnection | None = None

    async def __aenter__(self) -> Self:
        self._conn = await self._engine.connect()
        await self._conn.begin()
        self.users = SqlUserRepository(self._conn)
        self.refresh_tokens = SqlRefreshTokenRepository(self._conn)
        self.auth_events = SqlAuthEventLog(self._conn)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        conn = self._connection
        try:
            if conn.in_transaction():
                await conn.rollback()
        finally:
            await conn.close()
            self._conn = None

    async def commit(self) -> None:
        conn = self._connection
        await conn.commit()
        await conn.begin()

    @property
    def _connection(self) -> AsyncConnection:
        if self._conn is None:
            raise RuntimeError("Unit of Work is used outside 'async with'")
        return self._conn
