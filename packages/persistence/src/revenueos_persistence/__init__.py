"""Revenue OS persistence (A-07: RLS fail-closed).

Public surface:

* ``tenant_transaction(engine_or_conn, tenant_id)``: the only sanctioned way to
  set tenant context (transaction-local ``set_config``, D-05).
* ``assert_db_role_safe(conn)``: runtime DB-role startup check (ADR-Q6).
* ``create_app_engine(dsn, application_name=…, pool_size=…)``: runtime engine.
* ``rls_catalog_problems(conn)``: catalog-driven RLS self-check.
* ``new_id()``: application-generated UUIDv7.
* Migrations: ``revenueos-migrate upgrade head`` (env ``REVENUEOS_MIGRATION_DATABASE_URL``).
"""

from .catalog import NON_TENANT_TABLES, rls_catalog_problems, rls_catalog_snapshot
from .dsn import ForbiddenDatabaseUserError, MissingDatabaseUrlError, assert_dsn_user_allowed
from .engine import create_app_engine
from .ids import new_id
from .roles import UnsafeDatabaseRoleError, assert_db_role_safe, assert_migration_role_safe
from .tenancy import TenantContextError, tenant_transaction

__all__ = [
    "NON_TENANT_TABLES",
    "ForbiddenDatabaseUserError",
    "MissingDatabaseUrlError",
    "TenantContextError",
    "UnsafeDatabaseRoleError",
    "assert_db_role_safe",
    "assert_dsn_user_allowed",
    "assert_migration_role_safe",
    "create_app_engine",
    "new_id",
    "rls_catalog_problems",
    "rls_catalog_snapshot",
    "tenant_transaction",
]
