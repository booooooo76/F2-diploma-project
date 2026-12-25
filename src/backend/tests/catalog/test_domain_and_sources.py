"""Правила каталогу й адаптери джерел (Anti-Corruption Layer) без мережі.

HTTP імітується через httpx2.MockTransport: адаптер отримує заготовлену
відповідь Google Books чи Open Library, а тест перевіряє, що з неї вийшло.
"""

from collections.abc import Callable

import httpx2
import pytest

from babelshelf.modules.catalog.adapters.sources import (
    GoogleBooksSource,
    OpenLibrarySource,
    map_google_volume,
    map_open_library_doc,
)
from babelshelf.modules.catalog.domain.errors import SourceUnavailableError
from babelshelf.modules.catalog.domain.genres import GENRES, classify
from babelshelf.modules.catalog.domain.model import (
    EditionSource,
    is_valid_isbn13,
    isbn10_to_isbn13,
    normalize_query,
)

GOOGLE_VOLUME = {
    "id": "zyTCAlFPjgYC",
    "volumeInfo": {
        "title": "The Google Story",
        "authors": ["David A. Vise", "Mark Malseed"],
        "language": "en",
        "pageCount": 207,
        "categories": ["Business & Economics / Entrepreneurship", "Computers / General"],
        "industryIdentifiers": [
            {"type": "ISBN_10", "identifier": "0306406152"},
            {"type": "ISBN_13", "identifier": "9780306406157"},
        ],
        "imageLinks": {"thumbnail": "http://books.google.com/books/content?id=zyTCAlFPjgYC"},
    },
}

OPEN_LIBRARY_DOC = {
    "key": "/works/OL45804W",
    "title": "Fantastic Mr Fox",
    "author_name": ["Roald Dahl"],
    "isbn": ["0140328726", "9780140328721", "9780306406157"],
    "language": ["eng"],
    "number_of_pages_median": 96,
    "subject": [
        "Accessible book",
        "Uprising (Ukraine : 1768) fast (OCoLC)fst01355248",
        "Animals",
        "Foxes",
        "Fiction",
        "Farmers",
    ],
    "cover_i": 6498519,
}


# --- Домен -------------------------------------------------------------------------------


def test_isbn13_checksum_catches_single_wrong_digit() -> None:
    assert is_valid_isbn13("9780306406157")
    assert not is_valid_isbn13("9780306406158")
    assert not is_valid_isbn13("1234567890123")


def test_isbn10_is_converted_to_isbn13() -> None:
    assert isbn10_to_isbn13("0-306-40615-2") == "9780306406157"


def test_query_normalization_gives_one_cache_key_per_query() -> None:
    assert normalize_query("  Тіні   ЗАБУТИХ\tпредків ") == "тіні забутих предків"


@pytest.mark.parametrize(
    ("categories", "expected"),
    [
        (["Fiction / Fantasy / Epic"], ("fantasy",)),
        (["Fiction / Science Fiction / General"], ("science_fiction",)),
        (["Fiction / Historical / General"], ("historical_fiction",)),
        (["History / Europe / Eastern"], ("history",)),
        (["Juvenile Nonfiction / Science & Nature"], ("children",)),
        (["Nonfiction", "Computers / Programming"], ("technology",)),
        (["Social Science / Sociology"], ("society",)),
        (["Українська поезія"], ("poetry_drama",)),
        (["Fiction", "Detective and mystery stories"], ("detective",)),
        (["Fiction", "History"], ("general_fiction", "history")),
        (["Specimens", "Miniature books"], ()),
    ],
)
def test_source_categories_are_reduced_to_genre_dictionary(
    categories: list[str], expected: tuple[str, ...]
) -> None:
    assert classify(categories, 3) == expected


def test_genre_ids_are_unique_and_stable() -> None:
    assert [genre.id for genre in GENRES] == list(range(1, 21))
    assert len({genre.code for genre in GENRES}) == 20


# --- Відображення чужих форматів ---------------------------------------------------------


def test_google_volume_is_mapped_to_candidate() -> None:
    c = map_google_volume(GOOGLE_VOLUME)

    assert c is not None
    assert c.source is EditionSource.GOOGLE_BOOKS
    assert c.source_id == "zyTCAlFPjgYC"
    assert c.isbn13 == "9780306406157"
    assert c.authors == ("David A. Vise", "Mark Malseed")
    assert c.page_count == 207
    assert c.genres == ("business", "technology")
    assert c.cover_url is not None and c.cover_url.startswith("https://")


def test_google_volume_without_title_is_skipped() -> None:
    assert map_google_volume({"id": "x", "volumeInfo": {"authors": ["A"]}}) is None


def test_open_library_doc_is_mapped_with_preferred_isbn_and_clean_genres() -> None:
    c = map_open_library_doc(OPEN_LIBRARY_DOC, preferred_isbn="9780306406157")

    assert c is not None
    assert c.source_id == "OL45804W"
    assert c.isbn13 == "9780306406157"
    assert c.language == "en"
    assert c.genres == ("general_fiction",)
    assert c.cover_url == "https://covers.openlibrary.org/b/id/6498519-M.jpg"


# --- Класифікація збоїв HTTP -------------------------------------------------------------


def _client(handler: Callable[[httpx2.Request], httpx2.Response]) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


async def test_google_source_sends_query_as_parameter_and_parses_items() -> None:
    seen: list[httpx2.URL] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url)
        return httpx2.Response(200, json={"items": [GOOGLE_VOLUME]})

    found = await GoogleBooksSource(_client(handler)).search("google & co", 5)

    assert [c.title for c in found] == ["The Google Story"]
    assert seen[0].host == "www.googleapis.com"
    assert seen[0].params["q"] == "google & co"
    assert seen[0].params["maxResults"] == "5"


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_quota_and_server_errors_are_retryable(status: int) -> None:
    source = GoogleBooksSource(_client(lambda _: httpx2.Response(status)))

    with pytest.raises(SourceUnavailableError):
        await source.search("кобзар", 5)


async def test_timeout_is_retryable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(SourceUnavailableError):
        await OpenLibrarySource(_client(handler)).search("кобзар", 5)


async def test_other_client_errors_mean_nothing_found() -> None:
    source = GoogleBooksSource(_client(lambda _: httpx2.Response(400)))

    assert await source.search("кобзар", 5) == []


def test_open_library_text_search_does_not_take_isbn_of_random_edition() -> None:
    """Твір має коди всіх видань: чужий код приєднав би його до іншого перекладу."""
    assert map_open_library_doc(OPEN_LIBRARY_DOC).isbn13 is None  # type: ignore[union-attr]
    single = map_open_library_doc({**OPEN_LIBRARY_DOC, "isbn": ["9780306406157"]})
    assert single is not None
    assert single.isbn13 == "9780306406157"
