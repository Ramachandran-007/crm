"""The three tokens that ``tests/fixtures/qa_gate_env.sh`` puts into the environment, renewed during a long run.

They live 15 minutes, as every token does (D-11). The run can take longer, so before a test that finds one of them with less than
10 minutes left, all three are minted again by the same command, ``revenueos-dev-token env``, with its own limits. During one test they
never change, so a test compares an answer with the token that it has sent. Tokens that a test mints itself, expired ones too, are none of
these and are never touched."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
from pathlib import Path

COMMAND = Path(__file__).resolve().parent.parent / ".venv/bin/revenueos-dev-token"
NAMES = ("REVENUEOS_TOKEN_TENANT_A", "REVENUEOS_TOKEN_TENANT_B", "REVENUEOS_TOKEN_TENANT_A_NO_CREATE")
RENEW_BELOW_S = 600
# What the command may know: the profile, who the tenants are, and how the running API wants a token. No database address.
_FOR_THE_COMMAND = ("PATH", "REVENUEOS_ENV", "REVENUEOS_TENANT_A_ID", "REVENUEOS_TENANT_B_ID", "REVENUEOS_TOKEN_ISSUER", "REVENUEOS_TOKEN_AUDIENCE",
                    "REVENUEOS_TOKEN_KID", "REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS", "REVENUEOS_TOKEN_SKEW_SECONDS")


def claims(token: str) -> dict:
    """What the token says, unchecked. ``{}`` for a text that is no token, as the self-tests of the gate use it."""
    try:
        part = token.split(".")[1]
        found = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def renew_tokens(command: Path | str = COMMAND) -> bool:
    """Called before every test. ``True`` if there are new tokens."""
    held = {n: claims(os.environ.get(n, "")) for n in NAMES}
    if not any("exp" in c and c["exp"] - time.time() < RENEW_BELOW_S for c in held.values()):
        return False
    done = subprocess.run([str(command), "env"], env={k: os.environ[k] for k in _FOR_THE_COMMAND if k in os.environ},
                          capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise RuntimeError(f"revenueos-dev-token env failed ({done.returncode}): {done.stderr.strip()[:200]}")
    new = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    changed = {}
    for name, old in held.items():
        if not old:
            continue
        now = claims(new.get(name, ""))
        same = ("iss", "aud", "sub", "tenant_id", "roles")
        if {k: now.get(k) for k in same} != {k: old.get(k) for k in same}:
            raise RuntimeError(f"the new {name} is for somebody else")
        changed[name] = new[name]
    os.environ.update(changed)
    return True
