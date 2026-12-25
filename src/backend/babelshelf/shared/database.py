"""Доступ модуля до PostgreSQL лише під власною роллю (підрозділи 2.1.1, 2.1.2).

Застосунок має один пул з’єднань. На початку кожної транзакції вмикається роль
модуля і ``statement_timeout``; обидва налаштування діють до кінця транзакції,
тому з’єднання повертається в пул чистим. Запит до чужої схеми відхиляє сама
СУБД помилкою «permission denied», навіть якщо помилку пропустив import-linter.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import TracebackType
from typing import Self

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

STATEMENT_TIMEOUT_MS = 2000

_ENTER_ROLE = sa.text(
    "SELECT set_config('role', :role, true), set_config('statement_timeout', :timeout, true)"
)

_SWITCH_ROLE = sa.text("SELECT set_config('role', :role, true)")


class ModuleDatabase:
    """Пул з’єднань, прив’язаний до одного модуля."""

    def __init__(self, engine: AsyncEngine, module: str) -> None:
        self._engine = engine
        self._role = f"babelshelf_{module}"

    async def begin(self) -> AsyncConnection:
        """З’єднання з відкритою транзакцією під роллю модуля; закриває його викликач."""
        conn = await self._engine.connect()
        try:
            await conn.execute(
                _ENTER_ROLE, {"role": self._role, "timeout": str(STATEMENT_TIMEOUT_MS)}
            )
        except BaseException:
            await conn.close()
            raise
        return conn

    @asynccontextmanager
    async def role_in(self, conn: AsyncConnection) -> AsyncIterator[None]:
        """Тимчасово ввімкнути роль цього модуля в транзакції, яку відкрив інший модуль."""
        outer_role = await conn.scalar(sa.text("SELECT current_setting('role')"))
        await conn.execute(_SWITCH_ROLE, {"role": self._role})
        yield
        # Після винятку повертати роль не потрібно: транзакцію буде відкочено, а роль діє
        # лише до її кінця.
        await conn.execute(_SWITCH_ROLE, {"role": outer_role})

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncConnection]:
        """Транзакція, що фіксується після блоку ``async with`` або відкочується на винятку."""
        conn = await self.begin()
        try:
            yield conn
            await conn.commit()
        finally:
            await conn.close()


class ModuleUnitOfWork:
    """Unit of Work: одна транзакція на сценарій.

    Без ``commit()`` усі зміни відкочуються під час виходу з ``async with``.
    Після ``commit()`` з’єднання закрите: випадковий запит поза транзакцією
    завершиться помилкою, а не виконається без ролі модуля.
    """

    def __init__(self, database: ModuleDatabase) -> None:
        self._database = database
        self._conn: AsyncConnection | None = None

    def _bind(self, conn: AsyncConnection) -> None:
        """Створити репозиторії модуля на цьому з’єднанні."""
        raise NotImplementedError

    @classmethod
    @asynccontextmanager
    async def joined(cls, database: ModuleDatabase, conn: AsyncConnection) -> AsyncIterator[Self]:
        """Змінити дані модуля в чужій транзакції: зберігаються зміни обох модулів або жодні.

        Фіксує транзакцію лише той, хто її відкрив: ``commit()`` тут завершиться помилкою.
        """
        uow = cls(database)
        uow._bind(conn)
        async with database.role_in(conn):
            yield uow

    async def __aenter__(self) -> Self:
        self._conn = await self._database.begin()
        self._bind(self._conn)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._close()

    async def commit(self) -> None:
        if self._conn is None:
            raise RuntimeError("Unit of Work is already finished")
        await self._conn.commit()
        await self._close()

    async def _close(self) -> None:
        # Закриття з’єднання з відкритою транзакцією відкочує її.
        conn, self._conn = self._conn, None
        if conn is not None:
            await conn.close()
