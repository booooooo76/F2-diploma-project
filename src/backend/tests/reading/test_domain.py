"""Правила сесії читання і межі календарних періодів."""

import uuid
from datetime import date

import pytest

from babelshelf.modules.reading.domain.errors import InvalidSessionError
from babelshelf.modules.reading.domain.model import Period, SessionInput

TODAY = date(2026, 12, 25)


def session(
    day: date = TODAY, page_from: int = 1, page_to: int = 20, duration_min: int = 30
) -> SessionInput:
    return SessionInput(uuid.uuid4(), day, duration_min, page_from, page_to)


@pytest.mark.parametrize("day", [TODAY, date(2026, 12, 18)])
def test_session_up_to_7_days_old_is_accepted(day: date) -> None:
    session(day).check(TODAY, page_count=120)


@pytest.mark.parametrize("day", [date(2026, 12, 26), date(2026, 12, 17)])
def test_future_or_too_old_session_is_rejected(day: date) -> None:
    with pytest.raises(InvalidSessionError) as error:
        session(day).check(TODAY, page_count=120)
    assert error.value.field == "sessionDate"


def test_page_range_is_checked_against_itself_and_the_edition() -> None:
    session(page_from=10, page_to=10).check(TODAY, page_count=10)
    # Обсяг у каталозі приблизний, тому допуск — до півтора раза.
    session(page_to=180).check(TODAY, page_count=120)
    session(page_to=9000).check(TODAY, page_count=None)
    for page_from, page_to in [(10, 9), (1, 181)]:
        with pytest.raises(InvalidSessionError) as error:
            session(page_from=page_from, page_to=page_to).check(TODAY, page_count=120)
        assert error.value.field == "pageTo"


@pytest.mark.parametrize(
    ("period", "day", "first", "last"),
    [
        (Period.DAY, date(2026, 12, 25), date(2026, 12, 25), date(2026, 12, 25)),
        (Period.WEEK, date(2026, 12, 25), date(2026, 12, 21), date(2026, 12, 27)),
        (Period.WEEK, date(2027, 1, 1), date(2026, 12, 28), date(2027, 1, 3)),
        (Period.MONTH, date(2028, 2, 10), date(2028, 2, 1), date(2028, 2, 29)),
        (Period.YEAR, date(2026, 12, 25), date(2026, 1, 1), date(2026, 12, 31)),
    ],
)
def test_srs_fun_16_period_bounds(period: Period, day: date, first: date, last: date) -> None:
    assert period.bounds(day) == (first, last)
