"""Сутності модуля catalog і правила, що не залежать від інфраструктури."""

import re
import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from babelshelf.modules.catalog.domain.genres import BY_CODE


class EditionSource(StrEnum):
    GOOGLE_BOOKS = "google_books"
    OPEN_LIBRARY = "open_library"


@dataclass(frozen=True)
class EditionCandidate:
    """Видання, як його описало зовнішнє джерело, — ще без нашого ідентифікатора.

    Це результат Anti-Corruption Layer: структура відповіді Google Books чи
    Open Library далі адаптера не проникає.
    """

    source: EditionSource
    source_id: str
    title: str
    authors: tuple[str, ...] = ()
    isbn13: str | None = None
    language: str | None = None
    page_count: int | None = None
    cover_url: str | None = None
    genres: tuple[str, ...] = field(default=())
    """Коди з довідника жанрів (``domain/genres.py``)."""


@dataclass(frozen=True)
class Edition:
    """Видання у власному каталозі (``catalog.editions``)."""

    id: uuid.UUID
    title: str
    authors: tuple[str, ...]
    isbn13: str | None
    language: str | None
    page_count: int | None
    cover_url: str | None
    genres: tuple[str, ...]
    """Коди з довідника жанрів (``domain/genres.py``)."""

    @property
    def genre_ids(self) -> list[int]:
        """Номери жанрів для доменних подій (docs/events.md, розділ 5)."""
        return [BY_CODE[code].id for code in self.genres]


MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 200
MAX_GENRES_PER_EDITION = 3

_ISBN13 = re.compile(r"^97[89]\d{10}$")
_SPACES = re.compile(r"\s+")


def is_valid_isbn13(value: str) -> bool:
    """Формат 978/979 + 10 цифр і контрольна сума EAN-13.

    Контрольна сума ловить помилку декодування штрихкоду чи одну хибну цифру:
    сума цифр з вагами 1, 3, 1, 3… має ділитися на 10.
    """
    if not _ISBN13.match(value):
        return False
    total = sum(int(digit) * (1 if i % 2 == 0 else 3) for i, digit in enumerate(value))
    return total % 10 == 0


def normalize_query(query: str) -> str:
    """«  Тіні   ЗАБУТИХ предків » → «тіні забутих предків»: один запис кешу на запит."""
    return _SPACES.sub(" ", query).strip().lower()


def isbn10_to_isbn13(isbn10: str) -> str | None:
    """Старі видання мають лише ISBN-10; переводимо в ISBN-13 з префіксом 978."""
    digits = isbn10.replace("-", "").upper()
    if len(digits) != 10 or not digits[:9].isdigit():
        return None
    core = "978" + digits[:9]
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(core))
    return core + str((10 - total % 10) % 10)
