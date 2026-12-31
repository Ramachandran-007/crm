"""Alembic environment for Revenue OS.

Fail-closed rules, applied on every entry path (``revenueos-migrate`` or ``alembic``):

1. The DSN comes only from ``REVENUEOS_MIGRATION_DATABASE_URL``; unset -> refuse.
2. The DSN user is checked *before connecting*: forbidden names refuse (A-13).
3. After connecting, ``pg_roles`` is read for ``current_user``
   (``roles.assert_migration_role_safe``): an unsafe role refuses.
4. The runtime role that receives privileges must exist, must differ from the
   migration role, must be a member of no role and must pass ``roles.assert_privilege_target_safe``. The same holds for
   the S02 relay and purge roles (operator step A creates them) and for the S03 monitor role
   (``s03-operator.sh before-migration`` creates it). The monitor role must also equal
   ``role_catalog`` in every attribute and setting and in its connection limit (SR-123), and so must the
   S04 agent role (``s04-operator.sh before-migration`` creates it). All five
   names are fixed (``role_catalog``): migrations 0003 to 0005 write them into policy
   text, and the API and the relay start only as ``revenueos_app`` (SR-98, SR-100).
   ``REVENUEOS_APP_DB_ROLE``, ``REVENUEOS_RELAY_DB_ROLE``, ``REVENUEOS_PURGE_DB_ROLE``,
   ``REVENUEOS_MONITOR_DB_ROLE`` and ``REVENUEOS_AGENT_DB_ROLE`` may only repeat those names; any other
   value refuses before connecting.
5. Offline (SQL-script) mode is refused: the checks above cannot run there.

Every migration runs in one transaction (PostgreSQL transactional DDL).
"""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool

from revenueos_persistence.dsn import require_env_dsn, to_sqlalchemy_url
from revenueos_persistence.role_catalog import (
    AGENT_ROLE,
    APP_ROLE,
    MONITOR_ROLE,
    PURGE_ROLE,
    RELAY_ROLE,
    attribute_differences,
)
from revenueos_persistence.roles import (
    UnsafeDatabaseRoleError,
    assert_migration_role_safe,
    assert_privilege_target_safe,
)

MIGRATION_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
PINNED_ROLE_ENVS = {
    "REVENUEOS_APP_DB_ROLE": APP_ROLE,
    "REVENUEOS_RELAY_DB_ROLE": RELAY_ROLE,
    "REVENUEOS_PURGE_DB_ROLE": PURGE_ROLE,
    "REVENUEOS_MONITOR_DB_ROLE": MONITOR_ROLE,
    "REVENUEOS_AGENT_DB_ROLE": AGENT_ROLE,
}

config = context.config


def _pinned_roles() -> list[str]:
    for var, pinned in PINNED_ROLE_ENVS.items():
        if (os.environ.get(var) or pinned).strip() != pinned:
            raise UnsafeDatabaseRoleError(pinned, [f"{var.lower()}_differs_from_pinned_name"])
    return list(PINNED_ROLE_ENVS.values())


def run_migrations_online() -> None:
    dsn = require_env_dsn(MIGRATION_DSN_ENV)
    pinned_roles = _pinned_roles()
    engine = create_engine(
        to_sqlalchemy_url(dsn),
        poolclass=pool.NullPool,
        connect_args={"application_name": "revenueos-migrate"},
    )
    try:
        with engine.connect() as connection:
            assert_migration_role_safe(connection)
            for role in pinned_roles:
                assert_privilege_target_safe(connection, role)
            for role in (MONITOR_ROLE, AGENT_ROLE):
                if differences := attribute_differences(connection, role):
                    raise UnsafeDatabaseRoleError(role, differences)
            connection.rollback()

            config.attributes["app_role"] = APP_ROLE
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
