"""Правила, що не залежать від інфраструктури: політика паролів і часовий пояс."""

from collections.abc import Container
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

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


def check_timezone(timezone: str) -> None:
    if not timezone or len(timezone) > 64:
        raise InvalidTimezoneError(timezone)
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidTimezoneError(timezone) from None
