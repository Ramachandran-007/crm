"""``revenueos-seed`` (H-SEC-2 / H-SEC-4) against the compose PostgreSQL, database ``revenueos_test``.

Mechanics of the seed command only; QA's rows that consume the seed (S01-SEC-02, 36, 37)
are QA's (D-07).
"""

from __future__ import annotations

import stat
import uuid
from pathlib import Path

import pytest
from conftest import run_migrate, run_seed
from sqlalchemy import Engine, text

from revenueos_persistence import tenant_transaction
from revenueos_persistence.seed import SEED_TENANTS

pytestmark = pytest.mark.usefixtures("migrated")

EXPECTED = {t.letter: (t.id, t.status) for t in SEED_TENANTS}
EXPECTED_STDOUT = "".join(f"REVENUEOS_TENANT_{t.letter}_ID={t.id}\n" for t in SEED_TENANTS)
T_R = next(t for t in SEED_TENANTS if t.letter == "R")


def _row(engine: Engine, tid: uuid.UUID) -> tuple[str, object, object] | None:
    with tenant_transaction(engine, tid) as c:
        r = c.execute(text("SELECT status, created_at, updated_at FROM tenants WHERE id = :i"), {"i": tid}).one_or_none()
    return None if r is None else (r[0], r[1], r[2])


def _state(engine: Engine) -> dict[str, tuple[str, object, object] | None]:
    return {t.letter: _row(engine, t.id) for t in SEED_TENANTS}


def test_fixed_ids_are_distinct_uuidv7() -> None:
    ids = [t.id for t in SEED_TENANTS]
    assert len(set(ids)) == len(ids) == 4
    assert {t.letter for t in SEED_TENANTS} == {"A", "B", "S", "R"}
    assert all(u.version == 7 and u.variant == uuid.RFC_4122 for u in ids)
    assert EXPECTED["S"][1] == "suspended"
    assert {EXPECTED[k][1] for k in "ABR"} == {"active"}


def test_ids_subcommand_needs_no_database() -> None:
    r = run_seed("ids", dsn=None, extra_env={"REVENUEOS_ENV": ""})
    assert r.returncode == 0, r.stderr
    assert r.stdout == EXPECTED_STDOUT


def test_refuses_when_not_migrated(owner_dsn: str, owner_engine: Engine) -> None:
    assert run_migrate("downgrade", "base", dsn=owner_dsn).returncode == 0
    try:
        r = run_seed(dsn=owner_dsn)
        assert r.returncode == 2
        assert r.stderr.startswith("seed_refused:not_migrated")
        assert r.stdout == ""
    finally:
        up = run_migrate("upgrade", "head", dsn=owner_dsn)
        assert up.returncode == 0, up.stderr


def test_seed_creates_tenants_and_is_idempotent(owner_dsn: str, owner_engine: Engine, tmp_path: Path) -> None:
    env_file = tmp_path / "state" / "seed.env"
    r1 = run_seed("--env-file", str(env_file), dsn=owner_dsn)
    assert r1.returncode == 0, r1.stderr
    assert r1.stdout == EXPECTED_STDOUT  # stdout: KEY=VALUE lines only
    first = _state(owner_engine)
    for letter, (_, status) in EXPECTED.items():
        assert first[letter] is not None and first[letter][0] == status
    content = env_file.read_text()
    assert content.startswith("# ") and content.splitlines()[1:] == EXPECTED_STDOUT.splitlines()
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600

    r2 = run_seed(dsn=owner_dsn)  # bare command == `tenants`
    assert r2.returncode == 0, r2.stderr
    assert r2.stdout == EXPECTED_STDOUT
    assert _state(owner_engine) == first  # no new rows, no touched timestamps
    assert r2.stderr.count(" unchanged") == 4


def test_seed_converges_drifted_status(owner_dsn: str, owner_engine: Engine) -> None:
    assert run_seed(dsn=owner_dsn).returncode == 0
    a = SEED_TENANTS[0]
    with tenant_transaction(owner_engine, a.id) as c:
        c.execute(text("UPDATE tenants SET status = 'suspended', updated_at = now() WHERE id = :i"), {"i": a.id})
    r = run_seed(dsn=owner_dsn)
    assert r.returncode == 0, r.stderr
    assert f"tenant A {a.id} active converged" in r.stderr
    assert _row(owner_engine, a.id)[0] == "active"  # type: ignore[index]


def test_app_role_sees_each_seeded_tenant_only_in_its_context(owner_dsn: str, app_engine: Engine) -> None:
    assert run_seed(dsn=owner_dsn).returncode == 0
    for t in SEED_TENANTS:
        with tenant_transaction(app_engine, t.id) as c:
            rows = c.execute(text("SELECT id, status FROM tenants")).all()
        assert rows == [(t.id, t.status)]


def test_set_tenant_status_round_trip(owner_dsn: str, app_engine: Engine) -> None:
    assert run_seed(dsn=owner_dsn).returncode == 0
    r = run_seed("set-tenant-status", str(T_R.id), "suspended", dsn=owner_dsn)
    assert r.returncode == 0, r.stderr
    assert r.stdout == "REVENUEOS_TENANT_R_STATUS=suspended\n"
    # Committed: the very next app-role transaction sees it (no cache in the DB layer).
    with tenant_transaction(app_engine, T_R.id) as c:
        assert c.execute(text("SELECT status FROM tenants")).scalar_one() == "suspended"
    again = run_seed("set-tenant-status", str(T_R.id), "suspended", dsn=owner_dsn)
    assert again.returncode == 0 and "unchanged" in again.stderr
    back = run_seed("set-tenant-status", str(T_R.id), "active", dsn=owner_dsn)
    assert back.returncode == 0 and back.stdout == "REVENUEOS_TENANT_R_STATUS=active\n"
    with tenant_transaction(app_engine, T_R.id) as c:
        assert c.execute(text("SELECT status FROM tenants")).scalar_one() == "active"


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (("set-tenant-status", "not-a-uuid", "active"), "bad_tenant_id"),
        (("set-tenant-status", str(uuid.uuid4()), "active"), "unknown_tenant"),
        (("set-tenant-status", str(T_R.id), "closed"), "bad_status"),
        (("set-tenant-status", str(T_R.id), "ACTIVE"), "bad_status"),
    ],
)
def test_set_tenant_status_refusals(owner_dsn: str, owner_engine: Engine, args: tuple[str, ...], reason: str) -> None:
    assert run_seed(dsn=owner_dsn).returncode == 0
    before = _state(owner_engine)
    r = run_seed(*args, dsn=owner_dsn)
    assert r.returncode == 2
    assert r.stderr.startswith(f"seed_refused:{reason}")
    assert r.stdout == ""
    assert _state(owner_engine) == before


@pytest.mark.parametrize("env", ["", "production", "staging", "pilot", "prod"])
@pytest.mark.parametrize("args", [(), ("set-tenant-status", str(T_R.id), "suspended")])
def test_refused_outside_local_test(owner_dsn: str, owner_engine: Engine, env: str, args: tuple[str, ...]) -> None:
    before = _state(owner_engine)
    r = run_seed(*args, dsn=owner_dsn, extra_env={"REVENUEOS_ENV": env})
    assert r.returncode == 2
    assert r.stderr.startswith("seed_refused:profile")
    assert r.stdout == ""
    assert _state(owner_engine) == before


def test_refuses_without_dsn() -> None:
    r = run_seed(dsn=None)
    assert r.returncode == 2 and r.stderr.startswith("seed_refused:dsn_missing")


@pytest.mark.parametrize("user", ["revenueos_local_superuser", "postgres"])
def test_refuses_superuser_dsn_before_connecting(user: str) -> None:
    r = run_seed(dsn="postgresql" + "://" + f"{user}:not-a-password@127.0.0.1:1/revenueos_test")
    assert r.returncode == 2
    assert r.stderr.startswith("seed_refused:dsn_user")
    assert "not-a-password" not in r.stderr + r.stdout


def test_refuses_runtime_role(app_dsn: str, owner_engine: Engine) -> None:
    before = _state(owner_engine)
    r = run_seed(dsn=app_dsn)
    assert r.returncode == 2
    assert r.stderr.startswith("seed_refused:db_role")
    assert "does not own tenants" in r.stderr
    assert _state(owner_engine) == before
