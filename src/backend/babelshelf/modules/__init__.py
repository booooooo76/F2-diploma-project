"""Модулі за обмеженими контекстами (bounded contexts)."""

MODULE_SCHEMAS: tuple[str, ...] = (
    "identity",
    "catalog",
    "library",
    "scanner",
    "reading",
    "notes",
    "gamification",
)
"""Схеми PostgreSQL модулів; ``messaging`` — спільна схема outbox."""
