"""Помилки сценаріїв модуля reading."""


class ReadingError(Exception):
    """Базова помилка модуля."""


class InvalidSessionError(ReadingError):
    """Сесія порушує доменне правило; ``field`` — ім’я поля запиту."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


class EntryNotFoundError(ReadingError):
    """Запису бібліотеки не існує або він належить іншому користувачу."""


class BookNotBeingReadError(ReadingError):
    """Книгу позначено прочитаною або покинутою: спершу треба повернути її до читання."""
