"""Сутності модуля identity."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    READER = "reader"
    ADMIN = "admin"


class Tone(StrEnum):
    """Тон сповіщень гейміфікації (SRS-FUN-25)."""

    CLASSIC = "classic"
    IRONIC = "ironic"


class AuthEventType(StrEnum):
    """Події безпеки, що журналюються в identity.auth_events (SRS-NFR-SEC-10)."""

    LOGIN_SUCCEEDED = "login_succeeded"
    LOGIN_FAILED = "login_failed"
    LOGOUT = "logout"
    REFRESH_REUSE_DETECTED = "refresh_reuse_detected"


@dataclass(frozen=True)
class User:
    id: uuid.UUID
    email: str
    password_hash: str
    role: Role
    tone: Tone
    timezone: str
    created_at: datetime
    deleted_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return self.deleted_at is None


@dataclass(frozen=True)
class RefreshTokenRecord:
    """Запис про refresh-токен. Сам токен не зберігається — лише його хеш SHA-256."""

    id: uuid.UUID
    user_id: uuid.UUID
    family_id: uuid.UUID
    """Ланцюг ротації: усі токени, виданих після одного входу."""
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None


def normalize_email(email: str) -> str:
    """Одна адреса — один ключ: для лічильника невдалих входів і пошуку користувача."""
    return email.strip().lower()
