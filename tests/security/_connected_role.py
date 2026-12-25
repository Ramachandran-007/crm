"""SR-101 (S02_SECURITY_REVIEW section 17.4): the connected role check, called directly (QA-owned).

Since S02-SEC-19 the API refuses every login but ``revenueos_app`` by name, before it connects. So a boot test can no
longer show that the rules about the connected role work. These helpers call the two product functions on a connection
of the role in question and return the exact problem names. Both only read the catalog, and roll back.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from unittest import mock

from revenueos_testlib import report_blocked

OWNER = "revenueos_owner"
_PREFIX = "runtime DB role refused: "


def _product() -> tuple[Any, Any]:
    try:
        import revenueos_persistence as persistence
        from revenueos_api import profile_safety
    except ImportError:
        report_blocked("revenueos_api / revenueos_persistence are not installed in the test environment")
    return persistence, profile_safety


@contextmanager
def _engine(dsn: str) -> Iterator[Any]:
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    engine = create_engine(dsn.replace("postgresql://", "postgresql+psycopg://", 1), poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()


def shared_rule(dsn: str) -> list[str]:
    """``revenueos_persistence.assert_db_role_safe``: its problems, [] when it accepts."""
    persistence, _ = _product()
    with _engine(dsn) as engine, engine.connect() as conn:
        try:
            persistence.assert_db_role_safe(conn, migration_role=OWNER)
        except persistence.UnsafeDatabaseRoleError as exc:
            assert exc.check == "db_role"
            return sorted(exc.problems)
        finally:
            conn.rollback()
    return []


def api_check(dsn: str, *, without_shared_rule: bool = False, env: Mapping[str, str] | None = None) -> list[str]:
    """``revenueos_api.profile_safety.assert_db_role_check``: its problems, [] when it accepts. The shared rule refuses
    first; ``without_shared_rule`` switches it off to show what the API's own second line finds."""
    persistence, profile_safety = _product()
    off = mock.patch.object(persistence, "assert_db_role_safe", lambda conn, *, migration_role: {})
    with _engine(dsn) as engine, off if without_shared_rule else mock.MagicMock():
        try:
            profile_safety.assert_db_role_check(engine, dict(env or {}))
        except profile_safety.ProfileSafetyError as exc:
            assert exc.check == "db_role" and exc.detail.startswith(_PREFIX), (exc.check, exc.detail)
            return sorted(exc.detail.removeprefix(_PREFIX).split(","))
    return []
