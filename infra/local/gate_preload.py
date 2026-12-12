#!/usr/bin/env python3
"""Gate preload: create the S01-SEC-02 non-vacuity rows through the REAL API (ROS-001 gate harness).

The A-07 rows need >= 1 row per tenant (T_A, T_B) in every tenant table, "created by the seed and
accepted API POSTs" (S01_SECURITY_TEST_LIST §2.1, A07_RLS_DESIGN §8.2). The seed creates tenants
only, so this posts ONE valid goal per tenant over HTTP, with that tenant's synthetic token, and
requires 202. It never touches the database directly and asserts nothing about RLS (QA does that).

Body: docs/contracts/examples/goal_create.valid.json with a fresh marker in `intent` and
`execution.deadline` moved to now + 30 days (+05:30). Synthetic data only.

Env: REVENUEOS_API_URL, REVENUEOS_TOKEN_TENANT_A, REVENUEOS_TOKEN_TENANT_B.
Exit 0 when both POSTs return 202; 1 otherwise. Tokens are never printed.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "docs" / "contracts" / "examples" / "goal_create.valid.json"


def body() -> bytes:
    goal = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    goal["intent"] = f"gate-a07 preload {uuid.uuid4().hex}"
    goal["execution"]["deadline"] = (dt.datetime.now(ist) + dt.timedelta(days=30)).replace(microsecond=0).isoformat()
    return json.dumps(goal, separators=(",", ":")).encode()


def post(api: str, token: str) -> int:
    req = urllib.request.Request(  # noqa: S310 - main() admits only http://127.0.0.1 / localhost
        f"{api}/v1/goals",
        data=body(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Idempotency-Key": f"gate-{uuid.uuid4().hex}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - loopback API URL only
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def main() -> int:
    api = os.environ.get("REVENUEOS_API_URL", "")
    if not api.startswith(("http://127.0.0.1:", "http://localhost:")):
        print("gate-preload: REVENUEOS_API_URL must be a loopback http URL", file=sys.stderr)
        return 1
    ok = True
    for tenant in ("A", "B"):
        token = os.environ.get(f"REVENUEOS_TOKEN_TENANT_{tenant}", "")
        if not token:
            print(f"gate-preload: REVENUEOS_TOKEN_TENANT_{tenant} unset", file=sys.stderr)
            return 1
        status = post(api, token)
        print(f"gate-preload: tenant {tenant}: POST /v1/goals -> {status}")
        ok &= status == 202
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
