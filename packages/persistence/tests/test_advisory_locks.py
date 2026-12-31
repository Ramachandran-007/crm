"""``advisory_locks`` without a database: the key and the class numbers. What the locks do is in ``test_effect_guard_db.py``."""

from __future__ import annotations

import uuid

import pytest

from revenueos_persistence import advisory_locks


# The first 8 hex digits of `printf '\x01\x9b…' | sha256sum` over the 16 bytes of the ID, read as a signed number of 32 bits.
@pytest.mark.parametrize(
    ("tenant", "digest"),
    [
        ("019b1a00-5eed-7000-8000-00000000000a", "3f4b2503"),
        ("019b1a00-5eed-7000-8000-00000000000b", "72eed593"),
        ("019b1a00-5eed-7000-8000-000000000004", "be705fc3"),
    ],
)
def test_the_key_of_a_tenant(tenant: str, digest: str) -> None:
    """Fixed values: a program with another key would not meet the others at the gate, and nobody would notice."""
    key = advisory_locks.lock_key(uuid.UUID(tenant))
    assert key == int(digest, 16) - (2**32 if int(digest, 16) >= 2**31 else 0)
    assert -(2**31) <= key < 2**31


def test_the_tenants_class_number() -> None:
    """5001 is planned for S05, 5009 and 5010 for S09. ``check_shared_rows.py`` refuses a number that is used twice."""
    assert advisory_locks.TENANT.lock_class == 5002


def test_the_query_for_an_operator_only_reads() -> None:
    sql = advisory_locks.who_holds(advisory_locks.TENANT, -5)
    assert sql.startswith("SELECT ") and sql.count(";") == 1 and sql.endswith(";") and "\n" not in sql
    assert "l.classid = '5002'" in sql and "l.objid = '4294967291'" in sql
    exact = advisory_locks.who_blocks("revenueos-seed")
    assert exact.startswith("SELECT ") and exact.count(";") == 1 and exact.endswith(";") and "\n" not in exact
    for word in ("pg_terminate", "pg_cancel", "pg_advisory", "UPDATE", "DELETE"):
        assert word not in sql + exact
    for name in ("", "a' OR 'a", "a;", "a\n"):
        with pytest.raises(ValueError, match="not the name"):
            advisory_locks.who_blocks(name)
