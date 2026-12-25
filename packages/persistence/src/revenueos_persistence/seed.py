"""``revenueos-seed``: synthetic tenant seed (H-SEC-2 ``REVENUEOS_SEED_CMD``, H-SEC-4).

LOCAL/TEST ONLY. Synthetic data only: four fixed tenants, no people, no emails.

    revenueos-seed [tenants] [--env-file PATH]     # create/converge T_A, T_B, T_S, T_R
    revenueos-seed set-tenant-status <tenant_id> <active|suspended>
    revenueos-seed ids                             # print the fixed IDs; no DB access

Rules (fail closed):

* ``REVENUEOS_ENV`` must be ``local`` or ``test`` (unset means production, D-12).
* Connects only with ``REVENUEOS_MIGRATION_DATABASE_URL`` (the owner DSN). The DSN user
  is checked before connecting (never the superuser, A-13). After connecting, the role
  must pass ``assert_migration_role_safe`` (no superuser, no BYPASSRLS, no SET ROLE) and
  must own ``tenants`` (so the runtime role can never act as the seeder).
* The schema must be migrated (``tenants`` exists).
* FORCE RLS binds the owner, so every write runs in ``tenant_transaction`` for that
  tenant's own id.
* ``set-tenant-status`` accepts only the seeded synthetic tenant IDs.

Output contract: stdout carries ONLY ``KEY=VALUE`` lines (shell- and dotenv-safe: the
values are UUIDs or status words). Diagnostics go to stderr. ``--env-file PATH`` also
writes the same lines to PATH (mode 0600, atomic replace). Recommended path:
``packages/persistence/.state/seed.env`` (git-ignored by ``packages/persistence/.gitignore``).
On refusal: exit 2 and one stderr line ``seed_refused:<reason> ...`` with no password.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, create_engine, pool, text

from .dsn import ForbiddenDatabaseUserError, MissingDatabaseUrlError, require_env_dsn, to_sqlalchemy_url
from .roles import UnsafeDatabaseRoleError, assert_migration_role_safe
from .tenancy import tenant_transaction

__all__ = ["SEED_TENANTS", "SeedTenant", "main"]

SEED_PROFILES = frozenset({"local", "test"})
TENANT_STATUSES = ("active", "suspended")
OWNER_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"


@dataclass(frozen=True)
class SeedTenant:
    letter: str  # env var suffix: REVENUEOS_TENANT_<letter>_ID
    id: uuid.UUID
    legal_name: str
    status: str
    purpose: str


# Fixed synthetic UUIDv7s (timestamp 0x019b1a005eed, version 7, RFC 9562 variant).
# Changing them is a fixture change for QA: keep them stable.
SEED_TENANTS: tuple[SeedTenant, ...] = (
    SeedTenant("A", uuid.UUID("019b1a00-5eed-7000-8000-00000000000a"), "Synthetic Tenant A", "active", "T_A"),
    SeedTenant("B", uuid.UUID("019b1a00-5eed-7000-8000-00000000000b"), "Synthetic Tenant B", "active", "T_B"),
    SeedTenant("S", uuid.UUID("019b1a00-5eed-7000-8000-00000000000c"), "Synthetic Tenant S", "suspended",
               "T_S: suspended (S01-SEC-36)"),
    SeedTenant("R", uuid.UUID("019b1a00-5eed-7000-8000-00000000000d"), "Synthetic Tenant R", "active",
               "T_R: suspension-replay row (S01-SEC-37)"),
)
SEED_REGION = "in-synthetic"
_BY_ID = {t.id: t for t in SEED_TENANTS}

_UPSERT = text(
    """
    INSERT INTO tenants AS t (id, legal_name, region, status)
    VALUES (:id, :legal_name, :region, :status)
    ON CONFLICT (id) DO UPDATE
       SET legal_name = EXCLUDED.legal_name, region = EXCLUDED.region,
           status = EXCLUDED.status, updated_at = now()
     WHERE (t.legal_name, t.region, t.status) IS DISTINCT FROM
           (EXCLUDED.legal_name, EXCLUDED.region, EXCLUDED.status)
    RETURNING (xmax = 0) AS inserted
    """
)
_SET_STATUS = text(
    "UPDATE tenants SET status = :status, updated_at = now() WHERE id = :id AND status <> :status RETURNING id"
)
_EXISTS = text("SELECT status FROM tenants WHERE id = :id")


class SeedRefused(Exception):
    def __init__(self, reason: str, detail: str) -> None:
        self.reason = reason
        super().__init__(detail)


def _kv_lines(pairs: list[tuple[str, str]]) -> list[str]:
    return [f"{k}={v}" for k, v in pairs]


def id_lines() -> list[str]:
    return _kv_lines([(f"REVENUEOS_TENANT_{t.letter}_ID", str(t.id)) for t in SEED_TENANTS])


def _require_profile() -> None:
    env = (os.environ.get("REVENUEOS_ENV") or "production").strip()
    if env not in SEED_PROFILES:
        raise SeedRefused("profile", f"seeding needs REVENUEOS_ENV in {sorted(SEED_PROFILES)}")


def _owner_engine() -> Engine:
    try:
        dsn = require_env_dsn(OWNER_DSN_ENV)
    except MissingDatabaseUrlError as e:
        raise SeedRefused("dsn_missing", str(e)) from None
    except ForbiddenDatabaseUserError as e:
        raise SeedRefused("dsn_user", str(e)) from None
    engine = create_engine(
        to_sqlalchemy_url(dsn), poolclass=pool.NullPool, connect_args={"application_name": "revenueos-seed"}
    )
    with engine.connect() as conn:
        try:
            assert_migration_role_safe(conn)
        except UnsafeDatabaseRoleError as e:
            raise SeedRefused("db_role", str(e)) from None
        row = conn.execute(
            text(
                "SELECT c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user) "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = 'tenants' AND c.relkind = 'r'"
            )
        ).one_or_none()
        conn.rollback()
    if row is None:
        raise SeedRefused("not_migrated", "table tenants not found; run revenueos-migrate upgrade head first")
    if row[0] is not True:
        raise SeedRefused("db_role", "connected role does not own tenants; the seed runs as the migration owner")
    return engine


def _write_env_file(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".seed-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write("# Written by revenueos-seed. Synthetic local/test tenant IDs. Do not commit.\n")
            fh.write("\n".join(lines) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def seed_tenants(env_file: Path | None) -> list[str]:
    _require_profile()
    engine = _owner_engine()
    try:
        for t in SEED_TENANTS:
            with tenant_transaction(engine, t.id) as conn:
                res = conn.execute(
                    _UPSERT, {"id": t.id, "legal_name": t.legal_name, "region": SEED_REGION, "status": t.status}
                ).one_or_none()
            state = "unchanged" if res is None else ("created" if res.inserted else "converged")
            print(f"seed: tenant {t.letter} {t.id} {t.status} {state}", file=sys.stderr)
    finally:
        engine.dispose()
    lines = id_lines()
    if env_file is not None:
        _write_env_file(env_file, lines)
        print(f"seed: wrote {env_file}", file=sys.stderr)
    return lines


def set_tenant_status(raw_id: str, status: str) -> list[str]:
    _require_profile()
    try:
        tid = uuid.UUID(raw_id)
    except ValueError:
        raise SeedRefused("bad_tenant_id", "tenant_id is not a UUID") from None
    if tid not in _BY_ID:
        raise SeedRefused("unknown_tenant", "only seeded synthetic tenants can be changed")
    if status not in TENANT_STATUSES:
        raise SeedRefused("bad_status", f"status must be one of {list(TENANT_STATUSES)}")
    engine = _owner_engine()
    try:
        with tenant_transaction(engine, tid) as conn:
            if conn.execute(_EXISTS, {"id": tid}).one_or_none() is None:
                raise SeedRefused("unknown_tenant", "tenant is not seeded; run revenueos-seed first")
            changed = conn.execute(_SET_STATUS, {"id": tid, "status": status}).one_or_none() is not None
    finally:
        engine.dispose()
    t = _BY_ID[tid]
    print(f"seed: tenant {t.letter} {tid} {status} {'changed' if changed else 'unchanged'}", file=sys.stderr)
    return _kv_lines([(f"REVENUEOS_TENANT_{t.letter}_STATUS", status)])


_SUBCOMMANDS = {"tenants", "set-tenant-status", "ids"}


def main(argv: list[str] | None = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    if not args_in or (args_in[0] not in _SUBCOMMANDS and args_in[0] not in ("-h", "--help")):
        args_in.insert(0, "tenants")  # bare REVENUEOS_SEED_CMD seeds the tenants
    parser = argparse.ArgumentParser(prog="revenueos-seed", description="Synthetic local/test tenant seed.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_t = sub.add_parser("tenants", help="create/converge the synthetic tenants (default)")
    p_t.add_argument("--env-file", type=Path, default=None, help="also write the KEY=VALUE lines to this file")
    p_s = sub.add_parser("set-tenant-status", help="set a seeded tenant to active or suspended")
    p_s.add_argument("tenant_id")
    p_s.add_argument("status")
    sub.add_parser("ids", help="print the fixed synthetic tenant IDs (no database access)")
    args = parser.parse_args(args_in)
    try:
        if args.cmd == "ids":
            lines = id_lines()
        elif args.cmd == "tenants":
            lines = seed_tenants(args.env_file)
        else:
            lines = set_tenant_status(args.tenant_id, args.status)
    except SeedRefused as e:
        print(f"seed_refused:{e.reason} {e}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
