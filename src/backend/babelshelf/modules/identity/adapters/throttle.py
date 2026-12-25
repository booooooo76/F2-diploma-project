"""Блокування входу після невдалих спроб (SRS-NFR-SEC-04) на Redis.

Лічильник ведеться за хешем нормалізованої адреси, а не за обліковим записом:
так блокуються й спроби для неіснуючих адрес, і за поведінкою системи не можна
дізнатися, чи адреса зареєстрована. Адреса в Redis не зберігається відкрито.
"""

import hashlib

from redis.asyncio import Redis
from redis.exceptions import RedisError

from babelshelf.modules.identity.domain.errors import LoginLockedError
from babelshelf.shared.problems import ProblemError

MAX_FAILURES = 5
WINDOW_S = 15 * 60
LOCK_S = 15 * 60


def _key(kind: str, email: str) -> str:
    digest = hashlib.sha256(email.encode()).hexdigest()
    return f"identity:login:{kind}:{digest}"


class RedisLoginThrottle:
    def __init__(self, redis: "Redis") -> None:
        self._redis = redis

    async def ensure_allowed(self, email: str) -> None:
        try:
            ttl = await self._redis.ttl(_key("lock", email))
        except RedisError:
            # Fail-closed: без лічильника не можна обмежити перебір паролів.
            raise ProblemError(503, "Service Unavailable", headers={"Retry-After": "5"}) from None
        if ttl > 0:
            raise LoginLockedError(retry_after_s=int(ttl))

    async def register_failure(self, email: str) -> None:
        fail_key = _key("fail", email)
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(fail_key)
                pipe.expire(fail_key, WINDOW_S, nx=True)
                failures, _ = await pipe.execute()
            if int(failures) >= MAX_FAILURES:
                await self._redis.set(_key("lock", email), 1, ex=LOCK_S)
                await self._redis.delete(fail_key)
        except RedisError:
            raise ProblemError(503, "Service Unavailable", headers={"Retry-After": "5"}) from None

    async def reset(self, email: str) -> None:
        try:
            await self._redis.delete(_key("fail", email))
        except RedisError:
            pass  # успішний вхід уже відбувся; лічильник сам зникне через 15 хв
