"""``revenueos-dev-token``: LOCAL/TEST ONLY synthetic token issuer (ROS-003, D-11).

Signs with the COMMITTED synthetic test key (see ``revenueos_api.dev``). Refuses unless
``REVENUEOS_ENV`` is exactly ``local`` or ``test`` (unset means production, D-12).

    revenueos-dev-token mint --tenant A [--sub qa-principal-a1] [--roles business_owner] [--ttl 900]
    revenueos-dev-token env  [--seed-env-file packages/persistence/.state/seed.env] [--ttl 900]

``--tenant`` is a seeded tenant letter (A, B, S, R: read from ``REVENUEOS_TENANT_<L>_ID`` or the
seed env file written by ``revenueos-seed --env-file``) or a tenant UUID. ``mint`` prints one token.
``env`` prints ``KEY=VALUE`` lines for the QA suite: ``REVENUEOS_TOKEN_TENANT_A``, ``_B``,
``_A_NO_CREATE`` (role ``security_compliance``: goal.read only), ``REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE``,
``REVENUEOS_TOKEN_ISSUER``, ``_AUDIENCE``, ``_KID``, ``_SKEW_SECONDS``, ``_MAX_LIFETIME_SECONDS``.
Tokens are output only to stdout, never logged. The claims follow ``tests/security/_tokens.py``.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..config import DEFAULT_SKEW_SECONDS
from .synthetic_key import (
    SYNTHETIC_PRIVATE_KEY_PATH,
    SYNTHETIC_TOKEN_AUDIENCE,
    SYNTHETIC_TOKEN_ISSUER,
    SYNTHETIC_TOKEN_KID,
)

__all__ = ["main", "mint_token"]

ALLOWED_PROFILES = frozenset({"local", "test"})
MAX_TTL = 900  # D-11


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _compact(obj: object) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _load_private_key() -> Ed25519PrivateKey:
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    if not SYNTHETIC_PRIVATE_KEY_PATH.is_file():
        raise SystemExit("dev_token_refused:no_key the synthetic private key exists only in a source checkout")
    key = load_pem_private_key(SYNTHETIC_PRIVATE_KEY_PATH.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("dev_token_refused:bad_key")
    return key


def mint_token(*, tenant_id: uuid.UUID, sub: str, roles: list[str], ttl: int, now: int | None = None) -> str:
    if not (1 <= ttl <= MAX_TTL):
        raise ValueError("ttl must be within 1..900 seconds (D-11)")
    now = int(time.time()) if now is None else now
    header = {"alg": "EdDSA", "typ": "JWT", "kid": os.environ.get("REVENUEOS_TOKEN_KID") or SYNTHETIC_TOKEN_KID}
    claims = {
        "iss": os.environ.get("REVENUEOS_TOKEN_ISSUER") or SYNTHETIC_TOKEN_ISSUER,
        "aud": os.environ.get("REVENUEOS_TOKEN_AUDIENCE") or SYNTHETIC_TOKEN_AUDIENCE,
        "sub": sub,
        "tenant_id": str(tenant_id),
        "roles": roles,
        "iat": now,
        "nbf": now,
        "exp": now + ttl,
        "jti": str(uuid.uuid4()),
    }
    signing_input = f"{_b64url(_compact(header))}.{_b64url(_compact(claims))}"
    signature = _load_private_key().sign(signing_input.encode("ascii"))
    return f"{signing_input}.{_b64url(signature)}"


def _seed_ids(seed_env_file: Path | None) -> dict[str, str]:
    ids: dict[str, str] = {}
    if seed_env_file is not None:
        for line in seed_env_file.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name.startswith("REVENUEOS_TENANT_") and name.endswith("_ID"):
                ids[name] = value.strip()
    for letter in "ABSR":
        name = f"REVENUEOS_TENANT_{letter}_ID"
        if os.environ.get(name):
            ids[name] = os.environ[name]
    return ids


def _tenant(value: str, ids: dict[str, str]) -> uuid.UUID:
    if len(value) == 1 and value.upper() in "ABSR":
        name = f"REVENUEOS_TENANT_{value.upper()}_ID"
        if name not in ids:
            raise SystemExit(f"dev_token_refused:no_tenant {name} is not set (run revenueos-seed --env-file)")
        value = ids[name]
    return uuid.UUID(value)


def main(argv: list[str] | None = None) -> int:
    profile = os.environ.get("REVENUEOS_ENV") or "production"
    if profile not in ALLOWED_PROFILES:
        print("dev_token_refused:profile REVENUEOS_ENV must be local or test", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="revenueos-dev-token", description="LOCAL/TEST ONLY synthetic tokens.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_m = sub.add_parser("mint", help="print one token")
    p_m.add_argument("--tenant", required=True, help="A|B|S|R (seeded) or a tenant UUID")
    p_m.add_argument("--sub", default=None, help="principal subject (OpaqueId); default qa-principal-<tenant>1")
    p_m.add_argument("--roles", default="business_owner", help="comma-separated roles; '' for none")
    p_m.add_argument("--ttl", type=int, default=MAX_TTL)
    p_m.add_argument("--seed-env-file", type=Path, default=None)
    p_e = sub.add_parser("env", help="print KEY=VALUE lines for the QA suite")
    p_e.add_argument("--ttl", type=int, default=MAX_TTL)
    p_e.add_argument("--seed-env-file", type=Path, default=None)
    args = parser.parse_args(argv)

    ids = _seed_ids(args.seed_env_file)
    if args.cmd == "mint":
        roles = [r for r in args.roles.split(",") if r] if args.roles else []
        tenant = _tenant(args.tenant, ids)
        subject = args.sub or f"qa-principal-{args.tenant.lower() if len(args.tenant) == 1 else 'x'}1"
        print(mint_token(tenant_id=tenant, sub=subject, roles=roles, ttl=args.ttl))
        return 0

    tenant_a, tenant_b = _tenant("A", ids), _tenant("B", ids)
    lines = [
        f"REVENUEOS_TOKEN_TENANT_A={mint_token(tenant_id=tenant_a, sub='qa-principal-a1', roles=['business_owner'], ttl=args.ttl)}",
        f"REVENUEOS_TOKEN_TENANT_B={mint_token(tenant_id=tenant_b, sub='qa-principal-b1', roles=['business_owner'], ttl=args.ttl)}",
        "REVENUEOS_TOKEN_TENANT_A_NO_CREATE="
        + mint_token(tenant_id=tenant_a, sub="qa-principal-a-reader", roles=["security_compliance"], ttl=args.ttl),
        f"REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE={SYNTHETIC_PRIVATE_KEY_PATH}",
        f"REVENUEOS_TOKEN_ISSUER={os.environ.get('REVENUEOS_TOKEN_ISSUER') or SYNTHETIC_TOKEN_ISSUER}",
        f"REVENUEOS_TOKEN_AUDIENCE={os.environ.get('REVENUEOS_TOKEN_AUDIENCE') or SYNTHETIC_TOKEN_AUDIENCE}",
        f"REVENUEOS_TOKEN_KID={os.environ.get('REVENUEOS_TOKEN_KID') or SYNTHETIC_TOKEN_KID}",
        f"REVENUEOS_TOKEN_SKEW_SECONDS={os.environ.get('REVENUEOS_TOKEN_SKEW_SECONDS') or DEFAULT_SKEW_SECONDS}",
        f"REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS={os.environ.get('REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS') or MAX_TTL}",
    ]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
