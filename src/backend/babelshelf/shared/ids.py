"""Ідентифікатори UUIDv7 (RFC 9562).

UUIDv7 починається з часу створення в мілісекундах, тому нові рядки
додаються в кінець індексу B-Tree, а не в довільне місце, як з UUIDv4.
У стандартній бібліотеці ``uuid.uuid7`` з’являється лише в Python 3.14.
"""

import os
import time
import uuid


def uuid7() -> uuid.UUID:
    timestamp_ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    value = (timestamp_ms & ((1 << 48) - 1)) << 80  # 48 біт часу
    value |= 0x7 << 76  # версія 7
    value |= ((rand >> 62) & 0xFFF) << 64  # 12 випадкових біт
    value |= 0b10 << 62  # варіант RFC 9562
    value |= rand & ((1 << 62) - 1)  # 62 випадкові біти
    return uuid.UUID(int=value)
