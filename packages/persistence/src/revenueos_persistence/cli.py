"""``revenueos-migrate``: the project migration command (H-SEC-2 ``REVENUEOS_MIGRATE_CMD``).

    REVENUEOS_MIGRATION_DATABASE_URL=postgresql://revenueos_owner:example-owner-password@127.0.0.1:55432/revenueos_test \\
        revenueos-migrate upgrade head

Subcommands: ``upgrade <rev>``, ``downgrade <rev>``, ``current``, ``heads``.
``downgrade`` drops tables, so it is refused unless ``REVENUEOS_ENV`` is
``local`` or ``test`` (an unset ``REVENUEOS_ENV`` means production, D-12).
On refusal: exit code 2 and one stderr line ``migrate_refused:<reason>`` that
never contains a password.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from .dsn import ForbiddenDatabaseUserError, MissingDatabaseUrlError, require_env_dsn
from .roles import UnsafeDatabaseRoleError

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
DOWNGRADE_PROFILES = frozenset({"local", "test"})


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


def _refuse(reason: str, detail: str) -> int:
    print(f"migrate_refused:{reason} {detail}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="revenueos-migrate")
    sub = parser.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("upgrade")
    up.add_argument("revision", nargs="?", default="head")
    down = sub.add_parser("downgrade")
    down.add_argument("revision")
    sub.add_parser("current")
    sub.add_parser("heads")
    args = parser.parse_args(argv)

    cfg = alembic_config()
    if args.cmd == "heads":
        command.heads(cfg)
        return 0
    try:
        # Pre-connect check (also repeated inside env.py for direct alembic use).
        require_env_dsn("REVENUEOS_MIGRATION_DATABASE_URL")
        if args.cmd == "downgrade":
            env = (os.environ.get("REVENUEOS_ENV") or "production").strip()
            if env not in DOWNGRADE_PROFILES:
                return _refuse("profile", f"downgrade needs REVENUEOS_ENV in {sorted(DOWNGRADE_PROFILES)}")
            command.downgrade(cfg, args.revision)
        elif args.cmd == "upgrade":
            command.upgrade(cfg, args.revision)
        else:
            command.current(cfg, verbose=False)
    except MissingDatabaseUrlError as e:
        return _refuse("dsn_missing", str(e))
    except ForbiddenDatabaseUserError as e:
        return _refuse("dsn_user", str(e))
    except UnsafeDatabaseRoleError as e:
        return _refuse("db_role", str(e))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
