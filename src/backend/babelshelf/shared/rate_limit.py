"""Обмеження частоти запитів алгоритмом Token Bucket (SRS-NFR-SEC-04, SRS-NFR-SEC-05).

Відро місткістю ``capacity`` токенів поповнюється рівномірно: ``capacity`` токенів
за ``period_s`` секунд. Кожен запит забирає один токен; порожнє відро означає
відповідь 429 із заголовком Retry-After. Стан відра зберігається в Redis, а
перевірка й списання виконуються одним скриптом Lua — атомарно навіть для
кількох екземплярів API (розділ 2.4.5).
"""

import logging
import math
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from babelshelf.shared.problems import ProblemError

logger = logging.getLogger("babelshelf.rate_limit")

# KEYS[1] — ключ відра; ARGV[1] — місткість; ARGV[2] — швидкість поповнення, токенів/мс.
# Час береться з Redis (TIME), щоб розбіжність годинників екземплярів API не впливала.
_TOKEN_BUCKET_LUA = """
local capacity = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2] / 1000)
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
tokens = math.min(capacity, tokens + math.max(0, now - ts) * rate)
local allowed = 0
local retry_ms = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
else
  retry_ms = math.ceil((1 - tokens) / rate)
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', now)
redis.call('PEXPIRE', KEYS[1], math.ceil(capacity / rate))
return {allowed, retry_ms}
"""  # noqa: S105 - скрипт Lua, не пароль


@dataclass(frozen=True)
class BucketPolicy:
    name: str
    capacity: int
    period_s: int
    fail_open: bool
    """Поведінка за недоступного Redis: True — пропустити запит, False — відповісти 503."""


AUTH_PER_IP = BucketPolicy("auth-ip", capacity=20, period_s=60, fail_open=False)
API_PER_USER = BucketPolicy("api-user", capacity=60, period_s=60, fail_open=True)


class TokenBucketLimiter:
    def __init__(self, redis: "Redis") -> None:
        self._script = redis.register_script(_TOKEN_BUCKET_LUA)

    async def hit(self, policy: BucketPolicy, key: str) -> None:
        """Списує токен або піднімає ProblemError 429 (503, якщо Redis недоступний)."""
        rate_per_ms = policy.capacity / (policy.period_s * 1000)
        try:
            allowed, retry_ms = await self._script(
                keys=[f"ratelimit:{policy.name}:{key}"], args=[policy.capacity, rate_per_ms]
            )
        except RedisError:
            if policy.fail_open:
                logger.warning("Rate limiter unavailable, request allowed: %s", policy.name)
                return
            raise ProblemError(503, "Service Unavailable", headers={"Retry-After": "5"}) from None
        if not allowed:
            retry_after = max(1, math.ceil(int(retry_ms) / 1000))
            raise ProblemError(429, "Too Many Requests", headers={"Retry-After": str(retry_after)})
