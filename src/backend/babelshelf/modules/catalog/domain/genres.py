"""Довідник жанрів і зіставлення з категоріями джерел (docs/events.md, розділ 5).

Google Books дає категорії BISAC («Fiction / Fantasy / Epic»), Open Library — довільні
теми. Щоб навички гейміфікації не розпорошувалися між синонімами, усе зводиться до
20 жанрів. Їхні номери потрапляють у події назавжди: номер жанру не можна змінювати
чи використовувати повторно, можна лише додавати нові.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Genre:
    id: int
    code: str
    name: str
    branch: str


GENRES: tuple[Genre, ...] = (
    Genre(1, "fantasy", "Фентезі", "imagination"),
    Genre(2, "science_fiction", "Наукова фантастика", "imagination"),
    Genre(3, "horror", "Горор", "imagination"),
    Genre(4, "general_fiction", "Художня проза", "stories"),
    Genre(5, "detective", "Детектив і трилер", "stories"),
    Genre(6, "romance", "Романтична проза", "stories"),
    Genre(7, "historical_fiction", "Історична проза", "stories"),
    Genre(8, "children", "Дитяча література", "stories"),
    Genre(9, "comics", "Комікси", "stories"),
    Genre(10, "poetry_drama", "Поезія і драма", "stories"),
    Genre(11, "science", "Наука і природа", "knowledge"),
    Genre(12, "technology", "Технології", "knowledge"),
    Genre(13, "history", "Історія", "knowledge"),
    Genre(14, "biography", "Біографії та мемуари", "knowledge"),
    Genre(15, "society", "Суспільство", "knowledge"),
    Genre(16, "philosophy", "Філософія і релігія", "knowledge"),
    Genre(17, "arts", "Мистецтво", "knowledge"),
    Genre(18, "business", "Бізнес і економіка", "practice"),
    Genre(19, "psychology", "Психологія і саморозвиток", "practice"),
    Genre(20, "lifestyle", "Побут і здоров’я", "practice"),
)

BY_CODE = {genre.code: genre for genre in GENRES}

# Порядок важливий: перше правило, що спрацювало, визначає жанр категорії.
# «Historical fiction» має стояти вище за «fiction» і «history», «science fiction» —
# вище за «science». Кожен шаблон шукається від початку слова.
_RULES: tuple[tuple[str, str], ...] = (
    ("science_fiction", r"science fiction|sci-fi|dystopia|cyberpunk|наукова фантастика|фантастика"),
    ("fantasy", r"fantasy|magic|wizard|dragons?\b|фентезі"),
    ("horror", r"horror|ghost stories|vampire|горор|жахи"),
    (
        "historical_fiction",
        r"historical fiction|fiction / historical|fiction, historical|історичн\w+ (роман|проза)",
    ),
    ("detective", r"detective|mystery|crime|thriller|suspense|детектив|трилер"),
    ("romance", r"romance|love stories|любовн"),
    ("comics", r"comic|graphic novel|manga|комікс|манґа|манга"),
    ("children", r"juvenile|children|young adult|picture books|дит(яч|ин)"),
    ("poetry_drama", r"poe(try|ms?\b)|drama\b|plays\b|поез|вірш|драм"),
    ("biography", r"biograph|autobiograph|memoir|біограф|мемуар"),
    (
        "general_fiction",
        r"fiction|novels?\b|short stories|literary collections|роман|повіст|оповідан|проза",
    ),
    ("business", r"business|economics|management|marketing|finance|entrepreneur|бізнес|економік"),
    ("psychology", r"psycholog|self-help|personal growth|psychiatry|психолог|саморозвит"),
    ("technology", r"computer|programming|software|technology|engineering|програмуван|технолог"),
    ("philosophy", r"philosoph|religion|bible|theolog|ethics|філософ|реліг"),
    ("lifestyle", r"cooking|health|fitness|sports|travel|gardening|crafts|кулінар|здоров|подорож"),
    ("arts", r"arts?\b|music|photography|architecture|design\b|film|мистецтв|музик"),
    (
        "science",
        r"science\b|mathematic|physics|biology|chemistry|nature|medical|наук|математик|природ",
    ),
    ("history", r"histor|war\b|історі"),
    (
        "society",
        r"social science|politic|law\b|education|journalism|sociology|true crime|політик|суспіль|освіт",
    ),
)
_COMPILED = tuple((code, re.compile(rf"\b(?:{pattern})")) for code, pattern in _RULES)


def _classify_one(category: str) -> str | None:
    text = category.lower()
    if "nonfiction" in text or "non-fiction" in text:
        text = text.replace("non-fiction", " ").replace("nonfiction", " ")
    if text.startswith(("social science", "political science")):
        return "society"
    for code, pattern in _COMPILED:
        if pattern.search(text):
            return code
    return None


def classify(categories: Iterable[str], limit: int) -> tuple[str, ...]:
    """Категорії джерела → коди жанрів без повторів; нерозпізнані відкидаються.

    «Художня проза» — загальний жанр: якщо знайдено точніший жанр з гілок художньої
    літератури, вона нічого не додає і вилучається.
    """
    codes = list(dict.fromkeys(c for c in map(_classify_one, categories) if c))
    if "general_fiction" in codes and any(
        BY_CODE[c].branch in ("imagination", "stories") for c in codes if c != "general_fiction"
    ):
        codes.remove("general_fiction")
    return tuple(codes[:limit])
