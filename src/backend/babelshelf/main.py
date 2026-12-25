"""Точка входу API-застосунку (композиційний корінь процесу ``api``).

Запуск: ``uvicorn babelshelf.main:create_app --factory``.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from babelshelf import __version__
from babelshelf.config import Settings, get_settings
from babelshelf.modules.catalog.api import CatalogFacade
from babelshelf.modules.catalog.composition import build_catalog
from babelshelf.modules.catalog.http.router import router as catalog_router
from babelshelf.modules.identity.composition import build_identity
from babelshelf.modules.identity.http.router import auth_router, me_router
from babelshelf.modules.library.api import LibraryFacade
from babelshelf.modules.library.composition import build_library
from babelshelf.modules.library.http.router import router as library_router
from babelshelf.modules.reading.composition import build_reading
from babelshelf.modules.reading.http.router import router as reading_router
from babelshelf.shared.infrastructure import (
    Probe,
    create_engine,
    create_redis,
    postgres_probe,
    redis_probe,
)
from babelshelf.shared.problems import install_problem_handlers
from babelshelf.shared.request_context import RequestContextMiddleware
from babelshelf.system import health


def create_app(
    settings: Settings | None = None,
    probes: dict[str, Probe] | None = None,
) -> FastAPI:
    """Створює застосунок; ``probes`` підміняють реальні перевірки в тестах."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if probes is not None:
            app.state.probes = probes
            yield
            return
        engine = create_engine(settings.database_url, settings.db_pool_size)
        redis = create_redis(settings.redis_url)
        app.state.engine = engine
        app.state.redis = redis
        app.state.identity = build_identity(settings, engine, redis)
        app.state.catalog = build_catalog(settings, engine, redis)
        catalog = CatalogFacade(app.state.catalog)
        app.state.library = build_library(engine, redis, catalog)
        library = LibraryFacade(app.state.library)
        app.state.reading = build_reading(engine, redis, library, catalog)
        app.state.probes = {
            "postgres": postgres_probe(engine),
            "redis": redis_probe(redis),
        }
        try:
            yield
        finally:
            await app.state.catalog.aclose()
            await redis.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Babelshelf API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.environment == "production" else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.environment == "production" else "/api/openapi.json",
    )
    app.state.settings = settings
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)

    api = APIRouter(prefix=settings.api_prefix)
    api.include_router(health.router)
    api.include_router(auth_router)
    api.include_router(me_router)
    api.include_router(catalog_router)
    api.include_router(library_router)
    api.include_router(reading_router)
    app.include_router(api)
    return app
