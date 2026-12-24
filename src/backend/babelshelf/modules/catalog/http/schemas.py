"""DTO видання: спільний формат для /editions і записів бібліотеки.

За контрактом поле без значення у відповіді відсутнє, а не дорівнює ``null``, тому
маршрути з цим DTO мають ``response_model_exclude_none``.
"""

import uuid

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from babelshelf.modules.catalog.domain.genres import BY_CODE
from babelshelf.modules.catalog.domain.model import Edition


class EditionResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: uuid.UUID
    isbn13: str | None
    title: str
    authors: list[str]
    language: str | None
    page_count: int | None
    genres: list[str]
    cover_url: str | None

    @classmethod
    def of(cls, e: Edition) -> "EditionResponse":
        return cls(
            id=e.id,
            isbn13=e.isbn13,
            title=e.title,
            authors=list(e.authors),
            language=e.language,
            page_count=e.page_count,
            genres=[BY_CODE[code].name for code in e.genres],
            cover_url=e.cover_url,
        )
