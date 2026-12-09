"""DTO запитів і відповідей за контрактом docs/api/openapi.yaml.

``extra="forbid"`` відхиляє невідомі поля з кодом 422: клієнт не може,
наприклад, передати ``role: admin`` під час реєстрації (Mass Assignment, 2.4.3).
Імена полів у JSON — camelCase, як у контракті; у Python — snake_case.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pydantic.alias_generators import to_camel

from babelshelf.modules.identity.domain.model import Role, Tone, User


class _Dto(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class RegisterRequest(_Dto):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)
    timezone: str = Field(default="Europe/Kyiv", max_length=64)
    privacy_notice_accepted: Literal[True]


class LoginRequest(_Dto):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)


class AccessTokenResponse(_Dto):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105 - тип токена, не пароль
    expires_in: int


class UserResponse(_Dto):
    """Модель відповіді перелічує поля явно: password_hash сюди не потрапить."""

    id: uuid.UUID
    email: str
    role: Role
    tone: Tone
    timezone: str
    created_at: datetime

    @classmethod
    def of(cls, user: User) -> "UserResponse":
        return cls(
            id=user.id,
            email=user.email,
            role=user.role,
            tone=user.tone,
            timezone=user.timezone,
            created_at=user.created_at,
        )


class UserPatchRequest(_Dto):
    tone: Tone | None = None
    timezone: str | None = Field(default=None, max_length=64)
