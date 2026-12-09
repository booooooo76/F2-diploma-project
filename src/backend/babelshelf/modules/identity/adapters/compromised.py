"""Список скомпрометованих паролів (SRS-NFR-SEC-01).

Повний список (100 000 найпоширеніших паролів з витоків) підключається файлом
``BABELSHELF_COMPROMISED_PASSWORDS_FILE``: текст UTF-8, один пароль у рядку,
можна стиснути gzip. Без файлу діє короткий вбудований список найчастіших
паролів довжиною від 12 символів — коротші й так відсікає перевірка довжини.
"""

import gzip
import logging
from pathlib import Path

logger = logging.getLogger("babelshelf.identity")

BUILTIN = frozenset(
    {
        "123456789012",
        "1234567890123",
        "12345678910",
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


def load_compromised_passwords(path: Path | None) -> frozenset[str]:
    if path is None:
        logger.warning("Compromised password list file is not set; using built-in list")
        return BUILTIN
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="ignore") as lines:
        loaded = frozenset(line.strip().lower() for line in lines if line.strip())
    return loaded | BUILTIN
