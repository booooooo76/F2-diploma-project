"""Публічний фасад модуля identity.

Інші модулі імпортують з модуля identity лише цей файл; контракт перевіряє
import-linter (``lint-imports``). Фасад дає їм три речі:

- ``CurrentUser`` — хто робить запит (ідентифікатор, роль, часовий пояс);
- ``current_user`` — залежність FastAPI, що перевіряє access-токен
  (AuthenticationDependency, розділ 2.3.2) і ліміт 60 запитів/хв на користувача;
- ``require_role`` — перевірка ролі для маршрутизатора (AuthorizationGuards).

Приклад у маршруті іншого модуля::

    @router.get("/library")
    async def list_entries(user: Annotated[CurrentUser, Depends(current_user)]) -> ...
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from babelshelf.modules.identity.composition import IdentityModule
from babelshelf.modules.identity.domain.errors import InvalidAccessTokenError, UserNotFoundError
from babelshelf.modules.identity.domain.model import Role
from babelshelf.shared.problems import ProblemError
from babelshelf.shared.rate_limit import API_PER_USER

__all__ = ["CurrentUser", "Role", "current_user", "require_role"]

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """Користувач запиту. Ідентифікатор береться лише з підписаного токена,
    ніколи з тіла чи шляху запиту (захист від IDOR, підрозділ 2.4.3)."""

    id: uuid.UUID
    role: Role
    timezone: str
    """Часовий пояс IANA: за ним модулі визначають ``local_date`` доменних подій."""

    def local_date(self, moment: datetime) -> date:
        return moment.astimezone(ZoneInfo(self.timezone)).date()


def _unauthorized() -> ProblemError:
    return ProblemError(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    module: IdentityModule = request.app.state.identity
    if credentials is None:
        raise _unauthorized()
    try:
        claims = module.tokens.decode(credentials.credentials)
        # Видалений обліковий запис не автентифікується навіть із чинним токеном.
        user = await module.service.get_active_user(claims.user_id)
    except (InvalidAccessTokenError, UserNotFoundError):
        raise _unauthorized() from None
    await module.limiter.hit(API_PER_USER, str(claims.user_id))
    return CurrentUser(id=claims.user_id, role=claims.role, timezone=user.timezone)


def require_role(role: Role) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    async def guard(user: Annotated[CurrentUser, Depends(current_user)]) -> CurrentUser:
        if user.role != role:
            raise ProblemError(403, "Forbidden")
        return user

    return guard
