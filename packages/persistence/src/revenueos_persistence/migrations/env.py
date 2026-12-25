"""Alembic environment for Revenue OS.

Fail-closed rules, applied on every entry path (``revenueos-migrate`` or ``alembic``):

1. The DSN comes only from ``REVENUEOS_MIGRATION_DATABASE_URL``; unset -> refuse.
2. The DSN user is checked *before connecting*: forbidden names refuse (A-13).
3. After connecting, ``pg_roles`` is read for ``current_user``
   (``roles.assert_migration_role_safe``): an unsafe role refuses.
4. The runtime role that receives privileges must exist, must differ from the
   migration role and must pass ``roles.assert_privilege_target_safe``. The same holds for
   the S02 relay and purge roles (operator step A creates them). Migration 0003 names those
   two in literal policy text, so another name in ``REVENUEOS_RELAY_DB_ROLE`` or
   ``REVENUEOS_PURGE_DB_ROLE`` refuses instead of being half applied.
5. Offline (SQL-script) mode is refused: the checks above cannot run there.

Every migration runs in one transaction (PostgreSQL transactional DDL).
"""

from __future__ import annotations

import os
import re

from alembic import context
from sqlalchemy import create_engine, pool

from revenueos_persistence.dsn import require_env_dsn, to_sqlalchemy_url
from revenueos_persistence.role_catalog import PURGE_ROLE, RELAY_ROLE
from revenueos_persistence.roles import (
    UnsafeDatabaseRoleError,
    assert_migration_role_safe,
    assert_privilege_target_safe,
)

MIGRATION_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
APP_ROLE_ENV = "REVENUEOS_APP_DB_ROLE"
PINNED_ROLE_ENVS = {"REVENUEOS_RELAY_DB_ROLE": RELAY_ROLE, "REVENUEOS_PURGE_DB_ROLE": PURGE_ROLE}
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

config = context.config


def _app_role() -> str:
    role = (os.environ.get(APP_ROLE_ENV) or "revenueos_app").strip()
    if not _IDENT.fullmatch(role):
        raise SystemExit(f"{APP_ROLE_ENV} is not a safe identifier")
    return role


def _pinned_roles() -> list[str]:
    for var, pinned in PINNED_ROLE_ENVS.items():
        if (os.environ.get(var) or pinned).strip() != pinned:
            raise UnsafeDatabaseRoleError(pinned, [f"{var.lower()}_differs_from_pinned_name"])
    return list(PINNED_ROLE_ENVS.values())


def run_migrations_online() -> None:
    dsn = require_env_dsn(MIGRATION_DSN_ENV)
    app_role = _app_role()
    pinned_roles = _pinned_roles()
    if app_role in pinned_roles:
        raise UnsafeDatabaseRoleError(app_role, ["app_role_is_relay_or_purge_role"])
    engine = create_engine(
        to_sqlalchemy_url(dsn),
        poolclass=pool.NullPool,
        connect_args={"application_name": "revenueos-migrate"},
    )
    try:
        with engine.connect() as connection:
            assert_migration_role_safe(connection)
            for role in (app_role, *pinned_roles):
                assert_privilege_target_safe(connection, role)
            connection.rollback()

            config.attributes["app_role"] = app_role
            context.configure(
                connection=connection,
                target_metadata=None,
                transaction_per_migration=False,
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("offline migration mode is disabled (role checks cannot run); refusing")
run_migrations_online()
