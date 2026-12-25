"""Application-generated UUIDv7 identifiers (RFC 9562 §5.7; D-19: no sequences).

48-bit Unix-epoch milliseconds, version 7, 12 bits + 62 bits of randomness from
``secrets``. Python 3.12/3.13 has no ``uuid.uuid7``; this is a small, explicit
implementation. Monotonicity within one millisecond is not guaranteed (not
needed: IDs are keys, not an ordering contract).
"""

from __future__ import annotations

import secrets
import time
import uuid

__all__ = ["new_id"]


def new_id(*, now_ms: int | None = None) -> uuid.UUID:
    ms = time.time_ns() // 1_000_000 if now_ms is None else now_ms
    if not (0 <= ms < 1 << 48):
        raise ValueError("timestamp out of range for UUIDv7")
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return uuid.UUID(int=value)
