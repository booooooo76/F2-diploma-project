"""Маршрути модуля identity: /auth/* і /me (API-REQ-01…06, розділ 2.5.2).

Маршрутизатор лише перекладає HTTP на виклики сервісу і назад: DTO → аргументи,
результат → DTO, доменні помилки → problem+json. Логіки тут немає.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from babelshelf.modules.identity.api import CurrentUser, current_user
from babelshelf.modules.identity.application.ports import RequestMeta
from babelshelf.modules.identity.application.services import (
    REFRESH_TOKEN_TTL,
    IdentityService,
    IssuedTokens,
)
from babelshelf.modules.identity.composition import IdentityModule
from babelshelf.modules.identity.domain.errors import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    InvalidTimezoneError,
    LoginLockedError,
    UserNotFoundError,
    WeakPasswordError,
)
from babelshelf.modules.identity.http.schemas import (
    AccessTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserPatchRequest,
    UserResponse,
)
from babelshelf.shared.problems import ProblemError
from babelshelf.shared.rate_limit import AUTH_PER_IP
from babelshelf.shared.request_context import current_request_id

REFRESH_COOKIE = "refresh_token"


def _module(request: Request) -> IdentityModule:
    module: IdentityModule = request.app.state.identity
    return module


def _service(request: Request) -> IdentityService:
    return _module(request).service


def _meta(request: Request) -> RequestMeta:
    return RequestMeta(
        ip=request.client.host if request.client else None,
        correlation_id=current_request_id(),
    )


async def _limit_auth_by_ip(request: Request) -> None:
    """20 запитів за хвилину з однієї IP-адреси на /auth/* (SRS-NFR-SEC-04)."""
    ip = request.client.host if request.client else "unknown"
    await _module(request).limiter.hit(AUTH_PER_IP, ip)


Service = Annotated[IdentityService, Depends(_service)]
Meta = Annotated[RequestMeta, Depends(_meta)]
User = Annotated[CurrentUser, Depends(current_user)]

auth_router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(_limit_auth_by_ip)])
me_router = APIRouter(prefix="/me", tags=["auth"])


def _cookie_path(request: Request) -> str:
    # Cookie надсилається браузером лише на /api/v1/auth/*: інші запити його не несуть.
    prefix: str = request.app.state.settings.api_prefix
    return f"{prefix}/auth"


def _issue_response(
    request: Request, response: Response, tokens: IssuedTokens
) -> AccessTokenResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=int(REFRESH_TOKEN_TTL.total_seconds()),
        path=_cookie_path(request),
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return AccessTokenResponse(access_token=tokens.access_token, expires_in=tokens.access_ttl_s)


def _clear_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE, path=_cookie_path(request), secure=True, httponly=True, samesite="strict"
    )


# --- /auth -------------------------------------------------------------------------------


@auth_router.post(
    "/register",
    operation_id="registerUser",
    status_code=status.HTTP_201_CREATED,
    response_model=UserResponse,
)
async def register(body: RegisterRequest, service: Service) -> UserResponse:
    try:
        user = await service.register(body.email, body.password, body.timezone)
    except WeakPasswordError as exc:
        raise ProblemError(
            422,
            "Validation Failed",
            errors=[{"field": "body.password", "message": str(exc)}],
        ) from None
    except InvalidTimezoneError:
        raise ProblemError(
            422,
            "Validation Failed",
            errors=[{"field": "body.timezone", "message": "Unknown IANA time zone"}],
        ) from None
    except EmailAlreadyRegisteredError:
        raise ProblemError(409, "Conflict", "Email is already registered") from None
    return UserResponse.of(user)


@auth_router.post("/login", operation_id="login", response_model=AccessTokenResponse)
async def login(
    body: LoginRequest, request: Request, response: Response, service: Service, meta: Meta
) -> AccessTokenResponse:
    try:
        tokens = await service.login(body.email, body.password, meta)
    except InvalidCredentialsError:
        # Однакове повідомлення для «немає такої адреси» і «невірний пароль».
        raise ProblemError(
            401,
            "Unauthorized",
            "Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except LoginLockedError as exc:
        raise ProblemError(
            429,
            "Too Many Requests",
            "Too many failed login attempts",
            headers={"Retry-After": str(exc.retry_after_s)},
        ) from None
    return _issue_response(request, response, tokens)


@auth_router.post("/refresh", operation_id="refreshTokens", response_model=AccessTokenResponse)
async def refresh(
    request: Request,
    response: Response,
    service: Service,
    meta: Meta,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> AccessTokenResponse:
    if not refresh_token:
        raise ProblemError(401, "Unauthorized")
    try:
        tokens = await service.refresh(refresh_token, meta)
    except InvalidRefreshTokenError:
        raise ProblemError(401, "Unauthorized") from None
    return _issue_response(request, response, tokens)


@auth_router.post("/logout", operation_id="logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    service: Service,
    meta: Meta,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> Response:
    if not refresh_token:
        raise ProblemError(401, "Unauthorized")
    await service.logout(refresh_token, meta)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(request, response)
    return response


# --- /me ---------------------------------------------------------------------------------


@me_router.get("", operation_id="getCurrentUser", response_model=UserResponse)
async def get_me(user: User, service: Service) -> UserResponse:
    try:
        return UserResponse.of(await service.get_active_user(user.id))
    except UserNotFoundError:
        raise ProblemError(401, "Unauthorized") from None


@me_router.patch("", operation_id="updateCurrentUser", response_model=UserResponse)
async def patch_me(body: UserPatchRequest, user: User, service: Service) -> UserResponse:
    if body.tone is None and body.timezone is None:
        raise ProblemError(
            422, "Validation Failed", errors=[{"field": "body", "message": "Nothing to update"}]
        )
    try:
        updated = await service.update_profile(user.id, body.tone, body.timezone)
    except InvalidTimezoneError:
        raise ProblemError(
            422,
            "Validation Failed",
            errors=[{"field": "body.timezone", "message": "Unknown IANA time zone"}],
        ) from None
    except UserNotFoundError:
        raise ProblemError(401, "Unauthorized") from None
    return UserResponse.of(updated)
