"""Correlation ID запиту (RequestContextMiddleware, розділ 2.3.2).

Заголовок ``X-Request-ID`` клієнта приймається лише у форматі UUID, інакше
генерується новий ідентифікатор. Ідентифікатор повертається у відповіді і
доступний обробникам через :func:`current_request_id`.
"""

import uuid
from contextvars import ContextVar

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def current_request_id() -> str | None:
    return _request_id.get()


def _accept_or_generate(raw: str | None) -> str:
    if raw:
        try:
            return str(uuid.UUID(raw))
        except ValueError:
            pass
    return str(uuid.uuid4())


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw = None
        for name, value in scope["headers"]:
            if name.decode("latin-1").lower() == REQUEST_ID_HEADER.lower():
                raw = value.decode("latin-1")
                break
        request_id = _accept_or_generate(raw)
        # Значення не скидається після запиту навмисно: необроблений виняток
        # перехоплює зовнішній ServerErrorMiddleware, і обробник помилки 500
        # має отримати той самий ідентифікатор. Кожен запит ASGI-сервер
        # виконує в окремій задачі, тому значення не переходить між запитами.
        _request_id.set(request_id)

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        await self.app(scope, receive, send_with_id)
