"""Помилки модуля catalog."""


class CatalogError(Exception):
    """Базова помилка модуля."""


class SourceUnavailableError(CatalogError):
    """Джерело не відповіло: тайм-аут, 429 або 5xx. Варто повторити або взяти резервне."""


class CatalogUnavailableError(CatalogError):
    """Недоступні обидва джерела, і кеш не містить відповіді (API відповідає 503)."""


class EditionNotFoundError(CatalogError):
    """Видання з таким ідентифікатором немає в каталозі."""
