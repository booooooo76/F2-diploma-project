"""Список скомпрометованих паролів (SRS-NFR-SEC-01).

За замовчуванням використовується ``data/compromised-passwords.txt`` — паролі
довжиною від 12 символів зі списку NCSC «100 000 найпоширеніших паролів з витоків»
(SecLists, MIT; походження — ``data/NOTICE.md``). Коротші паролі відсікає перевірка
довжини, тому зберігати їх немає сенсу. Інший файл можна задати змінною
``BABELSHELF_COMPROMISED_PASSWORDS_FILE``: UTF-8, один пароль у рядку, можна gzip.
"""

import gzip
import logging
from pathlib import Path

logger = logging.getLogger("babelshelf.identity")

BUNDLED_FILE = Path(__file__).parent / "data" / "compromised-passwords.txt"

BUILTIN = frozenset(
    {
        "123456789012",
        "1234567890123",
        "111111111111",
        "000000000000",
        "qwertyuiop12",
        "qwerty123456",
        "1q2w3e4r5t6y",
        "1qaz2wsx3edc",
        "password1234",
        "password123!",
        "passwordpassword",
        "iloveyou1234",
        "abcdefghijkl",
        "qwertyuiopasdfgh",
        "123qweasdzxc",
        "aaaaaaaaaaaa",
        "abc123456789",
        "football1234",
        "princess1234",
    }
)


def load_compromised_passwords(path: Path | None = None) -> frozenset[str]:
    path = path or BUNDLED_FILE
    if not path.exists():
        logger.warning("Compromised password list %s not found; using built-in list", path)
        return BUILTIN
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="ignore") as lines:
        loaded = frozenset(line.strip().lower() for line in lines if line.strip())
    return loaded | BUILTIN
