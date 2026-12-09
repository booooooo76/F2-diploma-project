"""Алгоритм 3 (ResilientCatalogClient) на тестових дублерах: SRS-NFR-REL-04, SRS-FUN-07.

Імітуються збої джерел, а затримки між спробами не чекаються по-справжньому:
функція sleep лише записує, скільки секунд мала б чекати.
"""

import pytest

from babelshelf.modules.catalog.application.search import (
    CACHE_TTL_S,
    EMPTY_CACHE_TTL_S,
    CatalogService,
)
from babelshelf.modules.catalog.domain.errors import CatalogUnavailableError
from babelshelf.modules.catalog.domain.model import EditionSource
from tests.catalog.fakes import (
    FakeBreaker,
    FakeCache,
    FakeEditions,
    FakeSource,
    candidate,
    down,
)


class Harness:
    def __init__(
        self, primary: FakeSource, fallback: FakeSource, breaker_open: bool = False
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.breaker = FakeBreaker(is_open=breaker_open)
        self.cache = FakeCache()
        self.sleeps: list[float] = []

        async def sleep(seconds: float) -> None:
            self.sleeps.append(seconds)

        self.service = CatalogService(
            primary=primary,
            fallback=fallback,
            breaker=self.breaker,
            cache=self.cache,
            editions=FakeEditions(),
            sleep=sleep,
        )


async def test_srs_fun_07_found_editions_get_internal_ids_and_are_cached_for_7_days() -> None:
    h = Harness(FakeSource("google", [candidate()]), FakeSource("ol"))

    found = await h.service.search("  Тіні   ЗАБУТИХ предків ", 20)

    assert [e.title for e in found] == ["Тіні забутих предків"]
    assert h.primary.calls == ["тіні забутих предків"]
    [(cached, ttl)] = h.cache.data.values()
    assert cached == found
    assert ttl == CACHE_TTL_S
    assert h.breaker.successes == 1


async def test_cache_hit_does_not_call_sources() -> None:
    h = Harness(FakeSource("google", [candidate()]), FakeSource("ol"))
    await h.service.search("кобзар", 20)

    await h.service.search("КОБЗАР", 20)

    assert len(h.primary.calls) == 1


async def test_query_shorter_than_2_characters_never_reaches_sources() -> None:
    h = Harness(FakeSource("google"), FakeSource("ol"))

    assert await h.service.search(" a ", 20) == []
    assert h.primary.calls == []


async def test_empty_result_is_cached_for_1_hour_to_save_quota() -> None:
    h = Harness(FakeSource("google", []), FakeSource("ol"))

    assert await h.service.search("неіснуюча книга", 20) == []

    [(_, ttl)] = h.cache.data.values()
    assert ttl == EMPTY_CACHE_TTL_S


async def test_empty_fallback_answer_is_not_cached() -> None:
    """Open Library не знає назви кирилицею — це не привід годину не питати Google."""
    h = Harness(FakeSource("google", down(), down(), down()), FakeSource("ol", []))

    assert await h.service.search("тіні забутих предків", 20) == []

    assert h.cache.data == {}


async def test_srs_nfr_rel_04_three_attempts_with_backoff_then_fallback() -> None:
    fallback_hit = candidate("OL1W", source=EditionSource.OPEN_LIBRARY)
    h = Harness(FakeSource("google", down(), down(), down()), FakeSource("ol", [fallback_hit]))

    found = await h.service.search("кобзар", 20)

    assert len(h.primary.calls) == 3
    assert h.sleeps == [0.5, 1.0]
    assert h.breaker.failures == 1
    assert h.fallback.calls == ["кобзар"]
    assert [e.title for e in found] == [fallback_hit.title]


async def test_recovery_on_second_attempt_does_not_use_fallback() -> None:
    h = Harness(FakeSource("google", down(), [candidate()]), FakeSource("ol"))

    await h.service.search("кобзар", 20)

    assert len(h.primary.calls) == 2
    assert h.sleeps == [0.5]
    assert h.fallback.calls == []
    assert h.breaker.successes == 1


async def test_srs_nfr_rel_04_open_breaker_sends_requests_straight_to_fallback() -> None:
    h = Harness(FakeSource("google"), FakeSource("ol", [candidate("OL1W")]), breaker_open=True)

    await h.service.search("кобзар", 20)

    assert h.primary.calls == []
    assert h.fallback.calls == ["кобзар"]
    assert h.sleeps == []


async def test_both_sources_down_raise_catalog_unavailable_and_cache_nothing() -> None:
    h = Harness(FakeSource("google", down(), down(), down()), FakeSource("ol", down()))

    with pytest.raises(CatalogUnavailableError):
        await h.service.search("кобзар", 20)
    assert h.cache.data == {}


async def test_srs_fun_14_isbn_lookup_uses_isbn_query() -> None:
    h = Harness(FakeSource("google", [candidate(isbn13="9789660359963")]), FakeSource("ol"))

    found = await h.service.search_isbn("9789660359963")

    assert h.primary.calls == ["isbn:9789660359963"]
    assert found[0].isbn13 == "9789660359963"
