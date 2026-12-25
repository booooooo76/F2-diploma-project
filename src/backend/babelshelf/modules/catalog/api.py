"""Публічний фасад модуля catalog.

Інші модулі (library, reading, scanner) імпортують з catalog лише цей файл.
Вони отримують видання за ідентифікатором — наприклад, library перевіряє, що
видання існує, а reading бере жанри видання для навичок гейміфікації.
"""

import uuid
from collections.abc import Sequence

from fastapi import Request

from babelshelf.modules.catalog.composition import CatalogModule
from babelshelf.modules.catalog.domain.model import Edition

__all__ = ["CatalogFacade", "Edition", "catalog_facade"]


class CatalogFacade:
    def __init__(self, module: CatalogModule) -> None:
        self._module = module

    async def get_editions(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
        """Видання в порядку ідентифікаторів; відсутні пропускаються."""
        return await self._module.service.get_many(edition_ids)


def catalog_facade(request: Request) -> CatalogFacade:
    """Залежність FastAPI для маршрутів інших модулів."""
    module: CatalogModule = request.app.state.catalog
    return CatalogFacade(module)
