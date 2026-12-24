"""Бібліографічні джерела — Anti-Corruption Layer (таблиця 2.2 пояснювальної записки).

Кожен адаптер перетворює чужий формат JSON на ``EditionCandidate``. Якщо Google
змінить формат відповіді, правити доведеться лише цей файл.

Захист від SSRF (2.4.4): адреси джерел зашиті в коді, від клієнта приходить
лише текст запиту, який передається як параметр, а не як частина URL.
"""

import logging
from typing import Any

import httpx2

from babelshelf.modules.catalog.domain.errors import SourceUnavailableError
from babelshelf.modules.catalog.domain.genres import classify
from babelshelf.modules.catalog.domain.model import (
    MAX_GENRES_PER_EDITION,
    EditionCandidate,
    EditionSource,
    is_valid_isbn13,
    isbn10_to_isbn13,
)

logger = logging.getLogger("babelshelf.catalog")

REQUEST_TIMEOUT_S = 3.0
USER_AGENT = "Babelshelf/0.1 (diploma project; reading tracker)"


def create_http_client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        timeout=httpx2.Timeout(REQUEST_TIMEOUT_S),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=False,
    )


async def _get_json(
    client: httpx2.AsyncClient, source: str, url: str, params: dict[str, str]
) -> dict[str, Any] | None:
    """GET з класифікацією збоїв. None — запит відхилено як некоректний (4xx, крім 429)."""
    try:
        response = await client.get(url, params=params)
    except httpx2.TimeoutException:
        raise SourceUnavailableError(f"{source}: timeout") from None
    except httpx2.TransportError as exc:
        raise SourceUnavailableError(f"{source}: {type(exc).__name__}") from None
    if response.status_code == 429 or response.status_code >= 500:
        raise SourceUnavailableError(f"{source}: HTTP {response.status_code}")
    if response.status_code >= 400:
        logger.warning("%s rejected query: HTTP %d", source, response.status_code)
        return None
    try:
        data = response.json()
    except ValueError:
        raise SourceUnavailableError(f"{source}: malformed JSON") from None
    return data if isinstance(data, dict) else None


def _clip(text: str | None, limit: int) -> str | None:
    if not text:
        return None
    text = " ".join(text.split())
    return text[:limit] if text else None


def _authors(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    clipped = (_clip(str(v), 200) for v in values[:20])
    return tuple(a for a in clipped if a)


def _page_count(value: Any) -> int | None:
    return value if isinstance(value, int) and 1 <= value <= 10_000 else None


def _https(url: Any) -> str | None:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    return "https://" + url.removeprefix("http://").removeprefix("https://")


# --- Google Books ------------------------------------------------------------------------


class GoogleBooksSource:
    """https://developers.google.com/books/docs/v1/using — метод volumes.list."""

    name = "google_books"
    url = "https://www.googleapis.com/books/v1/volumes"

    def __init__(self, client: httpx2.AsyncClient, api_key: str | None = None) -> None:
        self._client = client
        self._api_key = api_key

    async def search(self, query: str, limit: int) -> list[EditionCandidate]:
        return await self._volumes(query, limit)

    async def search_isbn(self, isbn13: str) -> list[EditionCandidate]:
        return await self._volumes(f"isbn:{isbn13}", 5)

    async def _volumes(self, q: str, limit: int) -> list[EditionCandidate]:
        params = {"q": q, "maxResults": str(limit), "printType": "books"}
        if self._api_key:
            params["key"] = self._api_key
        data = await _get_json(self._client, self.name, self.url, params)
        items = (data or {}).get("items") or []
        candidates = (map_google_volume(item) for item in items if isinstance(item, dict))
        return [c for c in candidates if c is not None]


def map_google_volume(item: dict[str, Any]) -> EditionCandidate | None:
    info = item.get("volumeInfo")
    source_id = _clip(item.get("id"), 64)
    title = _clip(info.get("title"), 500) if isinstance(info, dict) else None
    if not isinstance(info, dict) or not source_id or not title:
        return None

    isbn13 = None
    for identifier in info.get("industryIdentifiers") or []:
        value = str(identifier.get("identifier", "")) if isinstance(identifier, dict) else ""
        kind = identifier.get("type") if isinstance(identifier, dict) else None
        candidate = (
            value if kind == "ISBN_13" else isbn10_to_isbn13(value) if kind == "ISBN_10" else None
        )
        if candidate and is_valid_isbn13(candidate):
            isbn13 = candidate
            if kind == "ISBN_13":
                break

    language = info.get("language")
    lang2 = language[:2].lower() if isinstance(language, str) and len(language) >= 2 else None
    categories = [str(c) for c in info.get("categories") or []]
    raw_images = info.get("imageLinks")
    images: dict[str, Any] = raw_images if isinstance(raw_images, dict) else {}
    return EditionCandidate(
        source=EditionSource.GOOGLE_BOOKS,
        source_id=source_id,
        title=title,
        authors=_authors(info.get("authors")),
        isbn13=isbn13,
        language=lang2,
        page_count=_page_count(info.get("pageCount")),
        cover_url=_https(images.get("thumbnail") or images.get("smallThumbnail")),
        genres=classify(categories, MAX_GENRES_PER_EDITION),
    )


# --- Open Library ------------------------------------------------------------------------

# Open Library позначає мови кодами ISO 639-2 (три літери); у нас — ISO 639-1 (дві).
_OL_LANGUAGES = {
    "ukr": "uk",
    "eng": "en",
    "rus": "ru",
    "pol": "pl",
    "ger": "de",
    "deu": "de",
    "fre": "fr",
    "fra": "fr",
    "spa": "es",
    "ita": "it",
    "jpn": "ja",
    "chi": "zh",
}


class OpenLibrarySource:
    """https://openlibrary.org/dev/docs/api/search — резервне джерело."""

    name = "open_library"
    url = "https://openlibrary.org/search.json"
    fields = "key,title,author_name,isbn,language,number_of_pages_median,subject,cover_i"

    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client

    async def search(self, query: str, limit: int) -> list[EditionCandidate]:
        return await self._search({"q": query, "limit": str(limit)}, preferred_isbn=None)

    async def search_isbn(self, isbn13: str) -> list[EditionCandidate]:
        return await self._search({"isbn": isbn13, "limit": "5"}, preferred_isbn=isbn13)

    async def _search(
        self, params: dict[str, str], preferred_isbn: str | None
    ) -> list[EditionCandidate]:
        data = await _get_json(self._client, self.name, self.url, {**params, "fields": self.fields})
        docs = (data or {}).get("docs") or []
        candidates = (map_open_library_doc(d, preferred_isbn) for d in docs if isinstance(d, dict))
        return [c for c in candidates if c is not None]


def map_open_library_doc(
    doc: dict[str, Any], preferred_isbn: str | None = None
) -> EditionCandidate | None:
    key = doc.get("key")
    title = _clip(doc.get("title"), 500)
    if not isinstance(key, str) or not title:
        return None

    isbns = [str(v) for v in doc.get("isbn") or []]
    valid = [i for i in isbns if is_valid_isbn13(i)]
    # Запис описує твір, а ``isbn`` містить коди всіх його видань різними мовами. Довільний
    # код приписав би твору чужий переклад, тому беремо лише шуканий або єдиний.
    isbn13 = preferred_isbn if preferred_isbn in valid else None
    if isbn13 is None and len(set(valid)) == 1:
        isbn13 = valid[0]

    languages = doc.get("language") or []
    language = _OL_LANGUAGES.get(str(languages[0])) if languages else None
    subjects = [str(s) for s in doc.get("subject") or []]
    cover_id = doc.get("cover_i")
    return EditionCandidate(
        source=EditionSource.OPEN_LIBRARY,
        source_id=key.removeprefix("/works/")[:64],
        title=title,
        authors=_authors(doc.get("author_name")),
        isbn13=isbn13,
        language=language,
        page_count=_page_count(doc.get("number_of_pages_median")),
        cover_url=(
            f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
            if isinstance(cover_id, int)
            else None
        ),
        genres=classify(subjects, MAX_GENRES_PER_EDITION),
    )
