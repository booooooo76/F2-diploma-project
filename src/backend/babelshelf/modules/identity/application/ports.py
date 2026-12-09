"""Порти модуля identity (патерн Ports and Adapters, розділ 2.1.3).

Сервіс застосунку знає лише ці інтерфейси. Реалізації (адаптери) лежать у
``adapters/``: PostgreSQL, Redis, Argon2, JWT. У тестах їх можна замінити.
"""

import uuid
from collections.abc import Container
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self

from babelshelf.modules.identity.domain.model import (
    AuthEventType,
    RefreshTokenRecord,
    Role,
    Tone,
    User,
)


@dataclass(frozen=True)
class RequestMeta:
    """Дані запиту для журналу безпеки: IP-адреса і Correlation ID."""

    ip: str | None
    correlation_id: str | None


class UserRepository(Protocol):
    async def get_by_email(self, email: str) -> User | None: ...
    async def get_by_id(self, user_id: uuid.UUID) -> User | None: ...
    async def add(self, user: User, privacy_accepted_at: datetime) -> bool:
        """Повертає False, якщо активний користувач із такою адресою вже існує."""
        ...

    async def set_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None: ...
    async def update_profile(
        self, user_id: uuid.UUID, tone: Tone | None, timezone: str | None
    ) -> User | None: ...


class RefreshTokenRepository(Protocol):
    async def add(
        self,
        token_id: uuid.UUID,
        user_id: uuid.UUID,
        family_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> None: ...

    async def consume(self, token_hash: str, now: datetime) -> RefreshTokenRecord | None:
        """Атомарно позначає чинний токен використаним; None, якщо токен нечинний."""
        ...

    async def find(self, token_hash: str) -> RefreshTokenRecord | None: ...
    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None: ...


class AuthEventLog(Protocol):
    async def record(
        self, event_type: AuthEventType, user_id: uuid.UUID | None, meta: RequestMeta
    ) -> None: ...


class IdentityUnitOfWork(Protocol):
    """Одна транзакція PostgreSQL: усі зміни фіксуються разом або не фіксуються."""

    @property
    def users(self) -> UserRepository: ...
    @property
    def refresh_tokens(self) -> RefreshTokenRepository: ...
    @property
    def auth_events(self) -> AuthEventLog: ...

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> IdentityUnitOfWork: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password_hash: str, password: str) -> bool: ...
    def needs_rehash(self, password_hash: str) -> bool: ...
    def verify_dummy(self, password: str) -> None:
        """Перевірка з фіктивним хешем: вирівнює час відповіді для невідомої адреси."""
        ...


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    role: Role


class AccessTokenCodec(Protocol):
    ttl_s: int

    def issue(self, user: User) -> str: ...
    def decode(self, token: str) -> AccessClaims:
        """Піднімає InvalidAccessTokenError, якщо підпис, строк або атрибути нечинні."""
        ...


class LoginThrottle(Protocol):
    """Лічильник невдалих входів за нормалізованою адресою (SRS-NFR-SEC-04)."""

    async def ensure_allowed(self, email: str) -> None: ...
    async def register_failure(self, email: str) -> None: ...
    async def reset(self, email: str) -> None: ...


CompromisedPasswords = Container[str]
