"""Помилки сценаріїв модуля identity.

Шар HTTP перетворює їх на відповіді problem+json (``http/router.py``).
"""


class IdentityError(Exception):
    """Базова помилка модуля."""


class WeakPasswordError(IdentityError):
    """Пароль не відповідає політиці SRS-NFR-SEC-01."""


class EmailAlreadyRegisteredError(IdentityError):
    """Адреса вже використовується активним обліковим записом."""


class InvalidTimezoneError(IdentityError):
    """Часовий пояс не є ідентифікатором IANA (наприклад, Europe/Kyiv)."""


class InvalidCredentialsError(IdentityError):
    """Невірна адреса або пароль. Повідомлення однакове для обох випадків."""


class LoginLockedError(IdentityError):
    """Вхід для адреси тимчасово заблоковано після 5 невдалих спроб (SRS-NFR-SEC-04)."""

    def __init__(self, retry_after_s: int) -> None:
        super().__init__(f"Login locked for {retry_after_s} s")
        self.retry_after_s = retry_after_s


class InvalidRefreshTokenError(IdentityError):
    """Refresh-токен відсутній, прострочений, анульований або вже використаний."""


class UserNotFoundError(IdentityError):
    """Користувача не існує або обліковий запис видалено."""


class InvalidAccessTokenError(IdentityError):
    """Access-токен відсутній, підроблений, прострочений або виданий іншою системою."""
