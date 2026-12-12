"""Shared helpers for the backend unit tests."""

from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Any

from revenueos_api.dev.synthetic_key import SYNTHETIC_TOKEN_AUDIENCE, SYNTHETIC_TOKEN_ISSUER

TENANT_A = uuid.UUID("019b1a00-5eed-7000-8000-00000000000a")
TENANT_B = uuid.UUID("019b1a00-5eed-7000-8000-00000000000b")
TENANT_S = uuid.UUID("019b1a00-5eed-7000-8000-00000000000c")
SKEW = 30


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def compact(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode("utf-8")


DROP = object()


def claims(now: int | None = None, **changes: Any) -> dict[str, Any]:
    now = int(time.time()) if now is None else now
    base = {
        "iss": SYNTHETIC_TOKEN_ISSUER,
        "aud": SYNTHETIC_TOKEN_AUDIENCE,
        "sub": "unit-principal-a1",
        "tenant_id": str(TENANT_A),
        "roles": ["business_owner"],
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        "jti": str(uuid.uuid4()),
    }
    base.update(changes)
    return {k: v for k, v in base.items() if v is not DROP}
