"""Помилки сценаріїв модуля library."""


class LibraryError(Exception):
    """Базова помилка модуля."""


class UnknownEditionError(LibraryError):
    """Видання немає в каталозі."""


class EditionAlreadyInLibraryError(LibraryError):
    """Видання вже є в бібліотеці користувача."""


class EntryNotFoundError(LibraryError):
    """Запису не існує або він належить іншому користувачу (для клієнта — однаково)."""


class VersionConflictError(LibraryError):
    """Запис змінено після того, як клієнт його прочитав (застарілий If-Match)."""
