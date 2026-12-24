"""Публічний фасад модуля catalog.

Інші модулі (library, reading, scanner) імпортують з catalog лише цей файл.
Вони отримують видання за ідентифікатором — наприклад, library перевіряє, що
видання існує, а reading бере жанри видання для навичок гейміфікації.
"""

import uuid
from collections.abc import Sequence

from babelshelf.modules.catalog.composition import CatalogModule
from babelshelf.modules.catalog.domain.model import Edition
from babelshelf.modules.catalog.http.schemas import EditionResponse

__all__ = ["CatalogFacade", "Edition", "EditionResponse"]


class CatalogFacade:
    def __init__(self, module: CatalogModule) -> None:
        self._module = module

    async def get_editions(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
        """Видання в порядку ідентифікаторів; відсутні пропускаються."""
        return await self._module.service.get_many(edition_ids)
