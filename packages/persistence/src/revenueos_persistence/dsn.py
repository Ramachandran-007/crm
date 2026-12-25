"""DSN handling. Checks run on the *parsed* DSN before any TCP connection is made.

* ``REVENUEOS_FORBIDDEN_DB_USERS`` (comma separated) lists role names that app,
  migration and test code must never connect as. Default:
  ``revenueos_local_superuser,postgres`` (ratified §5.1(4), A-13).
* A libpq URL ``postgresql://`` is turned into the SQLAlchemy psycopg 3 URL
  ``postgresql+psycopg://``. No other driver is accepted.
"""

from __future__ import annotations

import os
from urllib.parse import unquote, urlsplit

__all__ = [
    "DEFAULT_FORBIDDEN_DB_USERS",
    "ForbiddenDatabaseUserError",
    "MissingDatabaseUrlError",
    "assert_dsn_user_allowed",
    "dsn_user",
    "forbidden_db_users",
    "require_env_dsn",
    "to_sqlalchemy_url",
]

DEFAULT_FORBIDDEN_DB_USERS = ("revenueos_local_superuser", "postgres")


class MissingDatabaseUrlError(RuntimeError):
    """The required DSN environment variable is unset or empty."""


class ForbiddenDatabaseUserError(RuntimeError):
    """The DSN names a role that must never be used (superuser)."""


def forbidden_db_users() -> frozenset[str]:
    raw = os.environ.get("REVENUEOS_FORBIDDEN_DB_USERS", "")
    names = {n.strip() for n in raw.split(",") if n.strip()}
    # The defaults are always forbidden; the variable can only add names.
    return frozenset(names | set(DEFAULT_FORBIDDEN_DB_USERS))


def dsn_user(dsn: str) -> str | None:
    """Return the user name of a ``postgresql://`` URL, or ``None`` if absent."""
    parts = urlsplit(dsn)
    if parts.scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
        raise ValueError("DSN must be a postgresql:// URL")
    return unquote(parts.username) if parts.username else None


def assert_dsn_user_allowed(dsn: str) -> str:
    """Refuse (before connecting) a DSN without an explicit user or with a forbidden one.

    The error message names the check, never the password.
    """
    user = dsn_user(dsn)
    if not user:
        raise ForbiddenDatabaseUserError("DSN has no explicit user; refusing (fail closed)")
    if user in forbidden_db_users():
        raise ForbiddenDatabaseUserError(f"DSN user {user!r} is forbidden (superuser is never used)")
    return user


def require_env_dsn(var: str) -> str:
    value = (os.environ.get(var) or "").strip()
    if not value:
        raise MissingDatabaseUrlError(f"{var} is not set; refusing to guess a database")
    assert_dsn_user_allowed(value)
    return value


def to_sqlalchemy_url(dsn: str) -> str:
    """``postgresql://…`` -> ``postgresql+psycopg://…`` (psycopg 3 only)."""
    parts = urlsplit(dsn)
    if parts.scheme in ("postgresql", "postgres"):
        return "postgresql+psycopg" + dsn[len(parts.scheme) :]
    if parts.scheme == "postgresql+psycopg":
        return dsn
    raise ValueError("DSN must be a postgresql:// URL")
