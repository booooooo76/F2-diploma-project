"""Збирання модуля identity з адаптерів (композиційний корінь модуля).

Тут і лише тут вирішується, яка реалізація стоїть за кожним портом.
Викликається один раз під час старту API-застосунку (``main.py``).
"""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from babelshelf.config import Settings
from babelshelf.modules.identity.adapters.compromised import load_compromised_passwords
from babelshelf.modules.identity.adapters.security import (
    Argon2PasswordHasher,
    JwtAccessTokenCodec,
    load_or_generate_signing_key,
)
from babelshelf.modules.identity.adapters.sql import SqlIdentityUnitOfWork
from babelshelf.modules.identity.adapters.throttle import RedisLoginThrottle
from babelshelf.modules.identity.application.services import IdentityService
from babelshelf.shared.database import ModuleDatabase
from babelshelf.shared.rate_limit import TokenBucketLimiter


@dataclass(frozen=True)
class IdentityModule:
    service: IdentityService
    tokens: JwtAccessTokenCodec
    limiter: TokenBucketLimiter


def build_identity(settings: Settings, engine: AsyncEngine, redis: "Redis") -> IdentityModule:
    signing_key = load_or_generate_signing_key(
        settings.jwt_private_key_file,
        allow_ephemeral=settings.environment != "production",
    )
    tokens = JwtAccessTokenCodec(signing_key)
    database = ModuleDatabase(engine, "identity")
    service = IdentityService(
        uow=lambda: SqlIdentityUnitOfWork(database),
        hasher=Argon2PasswordHasher(),
        tokens=tokens,
        throttle=RedisLoginThrottle(redis),
        compromised=load_compromised_passwords(settings.compromised_passwords_file),
    )
    return IdentityModule(service=service, tokens=tokens, limiter=TokenBucketLimiter(redis))
