"""Ідемпотентність POST-запитів за заголовком Idempotency-Key (SRS-NFR-REL-03).

Клієнт створює ключ один раз на дію і повторює запит із тим самим ключем, якщо
не дочекався відповіді. Перший запит виконується, а його відповідь зберігається
в Redis на 24 год; повтори отримують її без повторного створення ресурсу.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Header
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError

from babelshelf.shared.problems import ProblemError

logger = logging.getLogger("babelshelf.idempotency")

RESPONSE_TTL_S = 24 * 3600
PENDING_TTL_S = 60
"""Скільки ключ вважається зайнятим, якщо процес аварійно завершився посеред запиту."""

IdempotencyKey = Annotated[uuid.UUID, Header(alias="Idempotency-Key")]


class IdempotencyGuard:
    def __init__(self, redis: "Redis") -> None:
        self._redis = redis

    async def run(
        self,
        user_id: uuid.UUID,
        operation: str,
        key: uuid.UUID,
        request_body: Any,
        action: Callable[[], Awaitable[tuple[int, Any]]],
    ) -> JSONResponse:
        """Виконати ``action`` один раз на ключ. ``action`` повертає код і тіло JSON."""
        redis_key = f"idem:{user_id}:{operation}:{key}"
        fingerprint = hashlib.sha256(json.dumps(request_body, sort_keys=True).encode()).hexdigest()
        try:
            claimed = await self._redis.set(
                redis_key, json.dumps({"fingerprint": fingerprint}), nx=True, ex=PENDING_TTL_S
            )
            stored = None if claimed else await self._redis.get(redis_key)
        except RedisError:
            # Без Redis запит виконується: від дублікатів захищають унікальні ключі СУБД
            # (для сесій читання — сам ключ ідемпотентності).
            logger.warning("Idempotency storage unavailable: %s", operation)
            status, body = await action()
            return JSONResponse(body, status_code=status)

        if not claimed:
            return _replay(stored, fingerprint)
        try:
            status, body = await action()
        except BaseException:
            # Відповіді немає, тож клієнт має право повторити запит із тим самим ключем.
            await self._forget(redis_key)
            raise
        await self._remember(redis_key, fingerprint, status, body)
        return JSONResponse(body, status_code=status)

    async def _forget(self, redis_key: str) -> None:
        try:
            await self._redis.delete(redis_key)
        except RedisError:
            logger.warning("Idempotency storage unavailable")

    async def _remember(self, redis_key: str, fingerprint: str, status: int, body: Any) -> None:
        record = json.dumps({"fingerprint": fingerprint, "status": status, "body": body})
        try:
            await self._redis.set(redis_key, record, ex=RESPONSE_TTL_S)
        except RedisError:
            logger.warning("Idempotency storage unavailable")


def _replay(stored: bytes | str | None, fingerprint: str) -> JSONResponse:
    record: dict[str, Any] = json.loads(stored) if stored else {"fingerprint": fingerprint}
    if record["fingerprint"] != fingerprint:
        raise ProblemError(
            422, "Validation Failed", "Idempotency-Key was already used with a different request"
        )
    if "status" not in record:
        raise ProblemError(
            409,
            "Conflict",
            "The original request is still being processed",
            headers={"Retry-After": "1"},
        )
    return JSONResponse(record["body"], status_code=record["status"])
