"""Сценарії модуля identity: реєстрація, вхід, оновлення токенів, вихід, профіль.

Вимоги: SRS-FUN-01…04, SRS-NFR-SEC-01…04, SRS-NFR-SEC-10; опис — підрозділ 2.4.2.
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from babelshelf.modules.identity.application.ports import (
    AccessTokenCodec,
    CompromisedPasswords,
    IdentityUnitOfWork,
    LoginThrottle,
    PasswordHasher,
    RequestMeta,
    UnitOfWorkFactory,
)
from babelshelf.modules.identity.domain.errors import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    UserNotFoundError,
)
from babelshelf.modules.identity.domain.model import (
    AuthEventType,
    Role,
    Tone,
    User,
    normalize_email,
)
from babelshelf.modules.identity.domain.policies import check_password, check_timezone
from babelshelf.shared.ids import uuid7

REFRESH_TOKEN_TTL = timedelta(days=30)


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    access_ttl_s: int
    refresh_token: str
    """Відкритий refresh-токен: віддається клієнту в cookie і ніде не зберігається."""
    refresh_expires_at: datetime


def _hash_refresh_token(token: str) -> str:
    # Токен випадковий (256 біт), тому достатньо SHA-256 без солі: перебір неможливий.
    return hashlib.sha256(token.encode()).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(UTC)


class IdentityService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        hasher: PasswordHasher,
        tokens: AccessTokenCodec,
        throttle: LoginThrottle,
        compromised: CompromisedPasswords,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._tokens = tokens
        self._throttle = throttle
        self._compromised = compromised
        self._clock = clock

    # --- SRS-FUN-01 -------------------------------------------------------------------

    async def register(self, email: str, password: str, timezone: str) -> User:
        check_password(password, self._compromised)
        check_timezone(timezone)
        now = self._clock()
        user = User(
            id=uuid7(),
            email=normalize_email(email),
            password_hash=self._hasher.hash(password),
            role=Role.READER,
            tone=Tone.CLASSIC,
            timezone=timezone,
            created_at=now,
        )
        async with self._uow() as uow:
            if not await uow.users.add(user, privacy_accepted_at=now):
                raise EmailAlreadyRegisteredError(user.email)
            await uow.commit()
        return user

    # --- SRS-FUN-02 -------------------------------------------------------------------

    async def login(self, email: str, password: str, meta: RequestMeta) -> IssuedTokens:
        email = normalize_email(email)
        await self._throttle.ensure_allowed(email)

        async with self._uow() as uow:
            user = await uow.users.get_by_email(email)
            if user is None or not user.is_active:
                # Хеш обчислюється і для невідомої адреси: інакше за часом відповіді
                # можна було б дізнатися, які адреси зареєстровані.
                self._hasher.verify_dummy(password)
                ok = False
            else:
                ok = self._hasher.verify(user.password_hash, password)

            if user is None or not ok:
                await uow.auth_events.record(
                    AuthEventType.LOGIN_FAILED, user.id if user else None, meta
                )
                await uow.commit()
                await self._throttle.register_failure(email)
                raise InvalidCredentialsError

            if self._hasher.needs_rehash(user.password_hash):
                await uow.users.set_password_hash(user.id, self._hasher.hash(password))
            tokens = await self._start_family(uow, user)
            await uow.auth_events.record(AuthEventType.LOGIN_SUCCEEDED, user.id, meta)
            await uow.commit()

        await self._throttle.reset(email)
        return tokens

    # --- SRS-FUN-03 -------------------------------------------------------------------

    async def refresh(self, refresh_token: str, meta: RequestMeta) -> IssuedTokens:
        token_hash = _hash_refresh_token(refresh_token)
        now = self._clock()
        async with self._uow() as uow:
            record = await uow.refresh_tokens.consume(token_hash, now)
            if record is None:
                await self._detect_reuse(uow, token_hash, now, meta)
                raise InvalidRefreshTokenError

            user = await uow.users.get_by_id(record.user_id)
            if user is None or not user.is_active:
                await uow.refresh_tokens.revoke_family(record.family_id, now)
                await uow.commit()
                raise InvalidRefreshTokenError

            tokens = await self._issue(uow, user, record.family_id)
            await uow.commit()
        return tokens

    async def _detect_reuse(
        self, uow: IdentityUnitOfWork, token_hash: str, now: datetime, meta: RequestMeta
    ) -> None:
        """Повторне пред’явлення використаного токена — ознака крадіжки (SRS-NFR-SEC-03).

        Легітимний клієнт завжди має новіший токен, тому той, хто прийшов зі старим,
        або зловмисник, або жертва, чий токен уже використав зловмисник. В обох
        випадках анулюється весь ланцюг: обом доведеться увійти заново.
        """
        existing = await uow.refresh_tokens.find(token_hash)
        if existing is None or existing.used_at is None or existing.expires_at <= now:
            return
        await uow.refresh_tokens.revoke_family(existing.family_id, now)
        await uow.auth_events.record(AuthEventType.REFRESH_REUSE_DETECTED, existing.user_id, meta)
        await uow.commit()

    # --- SRS-FUN-04 -------------------------------------------------------------------

    async def logout(self, refresh_token: str, meta: RequestMeta) -> None:
        """Анулює ланцюг токенів поточної сесії. Повторний вихід нічого не змінює."""
        token_hash = _hash_refresh_token(refresh_token)
        now = self._clock()
        async with self._uow() as uow:
            record = await uow.refresh_tokens.find(token_hash)
            if record is None or record.revoked_at is not None:
                return
            await uow.refresh_tokens.revoke_family(record.family_id, now)
            await uow.auth_events.record(AuthEventType.LOGOUT, record.user_id, meta)
            await uow.commit()

    # --- Профіль ----------------------------------------------------------------------

    async def get_active_user(self, user_id: uuid.UUID) -> User:
        async with self._uow() as uow:
            user = await uow.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UserNotFoundError
        return user

    async def update_profile(
        self, user_id: uuid.UUID, tone: Tone | None, timezone: str | None
    ) -> User:
        if timezone is not None:
            check_timezone(timezone)
        async with self._uow() as uow:
            user = await uow.users.update_profile(user_id, tone, timezone)
            if user is None:
                raise UserNotFoundError
            await uow.commit()
        return user

    # --- Допоміжне --------------------------------------------------------------------

    async def _start_family(self, uow: IdentityUnitOfWork, user: User) -> IssuedTokens:
        return await self._issue(uow, user, family_id=uuid7())

    async def _issue(
        self, uow: IdentityUnitOfWork, user: User, family_id: uuid.UUID
    ) -> IssuedTokens:
        refresh_token = secrets.token_urlsafe(32)
        expires_at = self._clock() + REFRESH_TOKEN_TTL
        await uow.refresh_tokens.add(
            token_id=uuid7(),
            user_id=user.id,
            family_id=family_id,
            token_hash=_hash_refresh_token(refresh_token),
            expires_at=expires_at,
        )
        return IssuedTokens(
            access_token=self._tokens.issue(user),
            access_ttl_s=self._tokens.ttl_s,
            refresh_token=refresh_token,
            refresh_expires_at=expires_at,
        )
