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
* Whatever can change a status takes the tenant's gate first (``advisory_locks``, SR-153). It waits for the effects that are
  running, at most 5 s each, and new ones wait behind it. No single lock is waited for longer than ``LOCK_SECONDS``.
* A status is stored in one transaction per tenant, at its end. A command that ends before that says that nothing was stored,
  also after Ctrl-C or SIGTERM. SIGKILL leaves no message, but the same is true: nothing is stored while the command waits.
  Its request can stay in the queue of the gate until ``LOCK_SECONDS`` are over, and new effects of the tenant wait behind it.

Output contract: stdout carries ONLY ``KEY=VALUE`` lines (shell- and dotenv-safe: the
values are UUIDs or status words). Diagnostics go to stderr. ``--env-file PATH`` also
writes the same lines to PATH (mode 0600, atomic replace). Recommended path:
``packages/persistence/.state/seed.env`` (git-ignored by ``packages/persistence/.gitignore``).
On refusal: exit 2 and one stderr line ``seed_refused:<reason> ...`` with no password; for ``busy`` more lines, ``seed: ...``:
who is or may be in the way (pid, role, since when), and a query for an administrator. Refused means that nothing was stored for the
tenant that the line names. Exit 3 and ``seed_unclear:<reason> ...``: the command ended while the change was being stored, so
it may be there or not; look at the status.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import tempfile
import threading
import uuid
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any, NoReturn

from sqlalchemy import Connection, Engine, Row, create_engine, pool, text
from sqlalchemy.exc import DBAPIError, OperationalError

from .advisory_locks import TENANT, hold_tenant_gate, lock_key, who_blocks, who_holds
from .dsn import ForbiddenDatabaseUserError, MissingDatabaseUrlError, require_env_dsn, to_sqlalchemy_url
from .role_catalog import LOCK_RIGHTS_MISSING, lock_rights_differences
from .roles import UnsafeDatabaseRoleError, assert_migration_role_safe
from .tenancy import tenant_transaction

__all__ = ["SEED_TENANTS", "SeedTenant", "main"]

SEED_PROFILES = frozenset({"local", "test"})
TENANT_STATUSES = ("active", "suspended")
OWNER_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
_PROGRAM = "revenueos-seed"  # its name in PostgreSQL
LOCK_SECONDS = 10  # twice the time limit of an effect's transaction, so running out means that something else holds the lock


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
_LOCK_LIMIT = text("SELECT set_config('lock_timeout', :limit, true)")
_LOCK_NOT_AVAILABLE = "55P03"
_NO_RIGHT = "42501"


class SeedRefused(Exception):
    def __init__(self, reason: str, detail: str, hints: Sequence[str] = ()) -> None:
        self.reason = reason
        self.hints = hints  # each a line of its own after the refusal
        super().__init__(detail)


class SeedUnclear(Exception):
    """The command ended, and it cannot say whether the change is stored."""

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
        to_sqlalchemy_url(dsn), poolclass=pool.NullPool, connect_args={"application_name": _PROGRAM}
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


class _Terminated(KeyboardInterrupt):
    """SIGTERM. The database driver ends a waiting statement on a KeyboardInterrupt, as for Ctrl-C."""


def _terminated(_signal: int, _frame: FrameType | None) -> NoReturn:
    raise _Terminated


def _holders(conn: Connection, tenant: SeedTenant) -> dict[str, Row[Any]]:
    """The transactions that have the tenant's gate, or a lock on ``tenants`` as one on a row brings it. It only reads.

    One that has both is there with its gate.
    """
    rows = conn.execute(text(who_holds(TENANT, lock_key(tenant.id)))).all()
    return {r.virtualtransaction: r for r in sorted(rows, key=lambda r: r.locktype == "advisory") if r.granted}


def _in_the_way(engine: Engine, tenant: SeedTenant, earlier: Collection[str], asked: datetime) -> list[str]:
    """After a lock was not free: who has it, as far as this role can see, and how an operator goes on. It ends nothing.

    PostgreSQL does not show this role when another role's transaction began. But one that had the gate before the command asked
    and has it now has been in the way all the time. Who has only a lock on a row may have one that is in nobody's way, as an
    insert brings it. So such a session is never named for sure, and the query for an administrator asks for the exact answer.
    """
    try:
        with engine.connect() as conn:
            now = _holders(conn, tenant)
    except OperationalError:
        now = {}
    since = f"{asked:%Y-%m-%d %H:%M:%S} UTC"
    all_the_time = {name: r for name, r in now.items() if name in earlier and r.locktype == "advisory"}
    held = [
        f"in the way {'since before ' + since if all_the_time else 'may be'}: pid {r.pid}, role {r.usename}, "
        f"program {r.application_name or '-'}"
        for r in (all_the_time or now).values()
    ]
    return [
        *(held or ["nobody has the lock any more"]),
        "to be sure, start this command again and, while it waits, run this as an administrator in the same database; it only reads: "
        + who_blocks(_PROGRAM),
        "this command ends no other session. An administrator can: SELECT pg_terminate_backend(<pid>);",
    ]


def _missing_rights(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        return [LOCK_RIGHTS_MISSING] if lock_rights_differences(conn) else []


@contextmanager
def _status_change(engine: Engine, tenant: SeedTenant) -> Iterator[Connection]:
    """A transaction that may write the status of ``tenant``: with the tenant's gate, and no lock is waited for without end.

    If it does not end well, the error says whether something was stored.
    """
    who = f"tenant {tenant.letter} {tenant.id}"
    storing = False
    earlier: Collection[str] = ()
    asked = datetime.now(UTC)
    try:
        with tenant_transaction(engine, tenant.id) as conn:
            earlier = _holders(conn, tenant).keys()
            conn.execute(_LOCK_LIMIT, {"limit": f"{LOCK_SECONDS}s"})
            hold_tenant_gate(conn, tenant.id)
            yield conn
            storing = True  # what follows is the commit
    except (DBAPIError, KeyboardInterrupt) as e:
        state = getattr(e.orig, "sqlstate", None) if isinstance(e, DBAPIError) else None
        why = f"database error {state or 'without a code'}" if isinstance(e, DBAPIError) else "the command was stopped"
        if storing:
            raise SeedUnclear("commit", f"{who}: {why} while the change was being stored. Look at the status") from None
        if state == _LOCK_NOT_AVAILABLE:
            raise SeedRefused(
                "busy",
                f"{who} was not changed, nothing was stored: a lock was not free within {LOCK_SECONDS} s. Try again. "
                "If it happens again, a session keeps a transaction open",
                _in_the_way(engine, tenant, earlier, asked),
            ) from None
        reason = "database" if isinstance(e, DBAPIError) else "stopped"
        hints = _missing_rights(engine) if state == _NO_RIGHT else ()
        raise SeedRefused(reason, f"{who} was not changed, nothing was stored: {why}", hints) from None


def seed_tenants(env_file: Path | None) -> list[str]:
    _require_profile()
    engine = _owner_engine()
    try:
        for t in SEED_TENANTS:
            with _status_change(engine, t) as conn:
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
        with _status_change(engine, _BY_ID[tid]) as conn:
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
    main_thread = threading.current_thread() is threading.main_thread()  # only there can a signal handler be set
    before = signal.signal(signal.SIGTERM, _terminated) if main_thread else None
    try:
        if args.cmd == "ids":
            lines = id_lines()
        elif args.cmd == "tenants":
            lines = seed_tenants(args.env_file)
        else:
            lines = set_tenant_status(args.tenant_id, args.status)
    except SeedRefused as e:
        print(f"seed_refused:{e.reason} {e}", file=sys.stderr)
        for hint in e.hints:
            print(f"seed: {hint}", file=sys.stderr)
        return 2
    except SeedUnclear as e:
        print(f"seed_unclear:{e.reason} {e}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:  # before, between or after the changes
        print("seed_unclear:stopped the command was stopped. Look at the status of the tenants", file=sys.stderr)
        return 3
    finally:
        if main_thread:
            signal.signal(signal.SIGTERM, before)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
