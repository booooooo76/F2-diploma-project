"""Сесія читання (SRS-FUN-15) і періоди статистики (SRS-FUN-16)."""

import calendar
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from babelshelf.modules.reading.domain.errors import InvalidSessionError

MAX_DAYS_BACK = 7
"""Давніші сесії не приймаються, щоб не можна було створити серію днів заднім числом."""

PAGE_COUNT_TOLERANCE = 1.5
"""Обсяг у каталозі може бути від іншого видання (Open Library дає медіану за всіма
виданнями твору), тому сторінка може перевищувати його, але не більше ніж у півтора раза."""


@dataclass(frozen=True)
class SessionInput:
    """Дані, які вводить читач."""

    library_entry_id: uuid.UUID
    session_date: date
    duration_min: int
    page_from: int
    page_to: int

    def check(self, today: date, page_count: int | None) -> None:
        """``today`` — поточна дата в часовому поясі користувача, а не сервера."""
        if self.page_to < self.page_from:
            raise InvalidSessionError("pageTo", "Must not be less than pageFrom")
        if page_count is not None and self.page_to > int(page_count * PAGE_COUNT_TOLERANCE):
            raise InvalidSessionError("pageTo", f"The edition has only {page_count} pages")
        if self.session_date > today:
            raise InvalidSessionError("sessionDate", "Must not be in the future")
        if self.session_date < today - timedelta(days=MAX_DAYS_BACK):
            raise InvalidSessionError(
                "sessionDate", f"Must not be earlier than {MAX_DAYS_BACK} days ago"
            )


@dataclass(frozen=True)
class ReadingSession:
    id: uuid.UUID
    user_id: uuid.UUID
    library_entry_id: uuid.UUID
    session_date: date
    duration_min: int
    page_from: int
    page_to: int
    created_at: datetime

    @property
    def pages(self) -> int:
        """Обидві межі включно: сесія зі сторінки 10 до сторінки 10 — це одна сторінка."""
        return self.page_to - self.page_from + 1


class Period(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"

    def bounds(self, day: date) -> tuple[date, date]:
        """Перший і останній день календарного періоду, що містить ``day``."""
        match self:
            case Period.DAY:
                return day, day
            case Period.WEEK:  # тиждень починається з понеділка (ISO 8601)
                monday = day - timedelta(days=day.weekday())
                return monday, monday + timedelta(days=6)
            case Period.MONTH:
                last = calendar.monthrange(day.year, day.month)[1]
                return day.replace(day=1), day.replace(day=last)
            case Period.YEAR:
                return date(day.year, 1, 1), date(day.year, 12, 31)


@dataclass(frozen=True)
class ReadingStats:
    period: Period
    first_day: date
    last_day: date
    pages: int
    minutes: int
    finished_editions: int
