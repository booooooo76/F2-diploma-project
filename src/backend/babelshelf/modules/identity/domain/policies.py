"""Правила, що не залежать від інфраструктури: політика паролів і часовий пояс."""

from collections.abc import Container
from functools import lru_cache
from zoneinfo import available_timezones

from babelshelf.modules.identity.domain.errors import InvalidTimezoneError, WeakPasswordError

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128


def check_password(password: str, compromised: Container[str]) -> None:
    """SRS-NFR-SEC-01: довжина 12–128 символів і відсутність у списку скомпрометованих.

    Вимог на кшталт «велика літера + цифра + символ» немає навмисно: за NIST SP 800-63B
    вони не підвищують стійкість, а довжина і перевірка за списком витоків — підвищують.
    """
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise WeakPasswordError(
            f"Password must be {PASSWORD_MIN_LENGTH}-{PASSWORD_MAX_LENGTH} characters long"
        )
    if password.lower() in compromised:
        raise WeakPasswordError("Password appears in a list of compromised passwords")


@lru_cache
def _known_timezones() -> frozenset[str]:
    # Службові записи бази tz, а не часові пояси місцевості.
    return frozenset(available_timezones() - {"Factory", "localtime", "posixrules"})


def check_timezone(timezone: str) -> None:
    """Звіряється з переліком IANA, а не з ``ZoneInfo(timezone)``: для назви групи
    («Europe») конструктор намагається відкрити каталог і падає з помилкою ОС."""
    if timezone not in _known_timezones():
        raise InvalidTimezoneError(timezone)
