"""Кеш результатів пошуку і Circuit Breaker у Redis.

Обидва спільні для всіх екземплярів API: якщо Google Books «ліг», про це
дізнаються всі процеси одразу, а не кожен окремо після власних 10 помилок.
Недоступність Redis не ламає пошук: кеш вважається порожнім, запобіжник —
замкненим (запити йдуть до джерела як звичайно).
"""

import json
import logging
import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from babelshelf.modules.catalog.domain.model import Edition

logger = logging.getLogger("babelshelf.catalog")


class RedisSearchCache:
    def __init__(self, redis: "Redis") -> None:
        self._redis = redis

    async def get(self, key: str) -> list[Edition] | None:
        try:
            raw = await self._redis.get(key)
        except RedisError:
            logger.warning("Search cache unavailable")
            return None
        if raw is None:
            return None
        return [_edition(item) for item in json.loads(raw)]

    async def set(self, key: str, editions: Sequence[Edition], ttl_s: int) -> None:
        payload = json.dumps([{**asdict(e), "id": str(e.id)} for e in editions])
        try:
            await self._redis.set(key, payload, ex=ttl_s)
        except RedisError:
            logger.warning("Search cache unavailable")


def _edition(item: dict[str, Any]) -> Edition:
    return Edition(
        id=uuid.UUID(item["id"]),
        title=item["title"],
        authors=tuple(item["authors"]),
        isbn13=item["isbn13"],
        language=item["language"],
        page_count=item["page_count"],
        cover_url=item["cover_url"],
        genres=tuple(item["genres"]),
    )


class RedisCircuitBreaker:
    """Запобіжник із трьома станами (SRS-NFR-REL-04).

    - **Замкнений** — запити йдуть до джерела; рахуються виклики й помилки у вікні 30 с.
    - **Розімкнений** — ≥ 10 викликів і ≥ 50 % помилок у вікні: 30 с запити одразу йдуть
      до резервного джерела, основне не турбують (ключ ``open`` з TTL 30 с).
    - **Напіввідкритий** — 30 с минуло, але позначка ``tripped`` ще стоїть: наступний
      запит пробний. Успіх — запобіжник замикається; помилка — знову розмикається.
    """

    window_s = 30
    open_s = 30
    min_calls = 10
    failure_ratio = 0.5

    def __init__(self, redis: "Redis", name: str) -> None:
        self._redis = redis
        self._prefix = f"catalog:breaker:{name}"

    def _window_key(self) -> str:
        return f"{self._prefix}:window:{int(time.time()) // self.window_s}"

    async def state(self) -> str:
        try:
            if await self._redis.exists(f"{self._prefix}:open"):
                return "open"
            if await self._redis.exists(f"{self._prefix}:tripped"):
                return "half_open"
        except RedisError:
            pass
        return "closed"

    async def allow_request(self) -> bool:
        return await self.state() != "open"

    async def record_success(self) -> None:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.delete(f"{self._prefix}:tripped")
                pipe.hincrby(self._window_key(), "calls", 1)
                pipe.expire(self._window_key(), self.window_s * 2)
                await pipe.execute()
        except RedisError:
            logger.warning("Circuit breaker storage unavailable")

    async def record_failure(self) -> None:
        window = self._window_key()
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.hincrby(window, "calls", 1)
                pipe.hincrby(window, "failures", 1)
                pipe.expire(window, self.window_s * 2)
                pipe.exists(f"{self._prefix}:tripped")
                calls, failures, _, half_open = await pipe.execute()
            if half_open or (calls >= self.min_calls and failures / calls >= self.failure_ratio):
                await self._redis.set(f"{self._prefix}:open", 1, ex=self.open_s)
                await self._redis.set(f"{self._prefix}:tripped", 1)
                logger.warning("Circuit breaker opened: %s", self._prefix)
        except RedisError:
            logger.warning("Circuit breaker storage unavailable")
