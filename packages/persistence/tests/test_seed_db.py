"""``revenueos-seed`` (H-SEC-2 / H-SEC-4) against the compose PostgreSQL, database ``revenueos_test``.

Mechanics of the seed command only; QA's rows that consume the seed (S01-SEC-02, 36, 37)
are QA's (D-07).
"""

from __future__ import annotations

import re
import signal
import stat
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import run_migrate, run_seed
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from revenueos_persistence import seed, tenant_transaction
from revenueos_persistence.advisory_locks import TENANT, SharedRow, lock_key, share_row, share_tenant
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


# ---- SR-153: the command takes the tenant's gate, and does not wait without end ------------------------------------------


@pytest.fixture
def here(owner_dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The command in this process, on seeded tenants."""
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    monkeypatch.setenv(seed.OWNER_DSN_ENV, owner_dsn)
    assert seed.main([]) == 0


# So that a command without a limit makes a test red, not endless.
BOUND = text("SELECT set_config('transaction_timeout', '20s', true)")


@contextmanager
def _in_the_gate(app: Engine) -> Iterator[None]:
    """The gate without the row, so that only the gate can be what the command waits for."""
    with tenant_transaction(app, T_R.id) as c:
        c.execute(BOUND)
        share_row(c, SharedRow(TENANT.lock_class, "tenants", text("SELECT 1")), lock_key(T_R.id), {})
        yield


@contextmanager
def _on_the_row(app: Engine) -> Iterator[None]:
    """The row without the gate: SQL that goes past it, or a program from before SR-153."""
    with tenant_transaction(app, T_R.id) as c:
        c.execute(BOUND)
        c.execute(text("SELECT 1 FROM tenants FOR SHARE"))
        yield


def _holder(owner: Engine) -> int:
    """The session that has the gate or the row of tenant R."""
    sql = """SELECT DISTINCT pid FROM pg_locks WHERE pid <> pg_backend_pid() AND granted
              AND ((locktype = 'advisory' AND classid = CAST(:c AS oid)) OR (relation = 'tenants'::regclass AND mode = 'RowShareLock'))"""
    with owner.connect() as c:
        return int(c.execute(text(sql), {"c": TENANT.lock_class}).scalar_one())


@pytest.mark.usefixtures("here")
def test_a_suspension_waits_for_an_effect_that_is_in_the_gate(app_engine: Engine, owner_engine: Engine) -> None:
    done: list[int] = []
    command = threading.Thread(target=lambda: done.append(seed.main(["set-tenant-status", str(T_R.id), "suspended"])), daemon=True)
    with _in_the_gate(app_engine):
        command.start()
        command.join(1.5)
        assert command.is_alive() and _row(owner_engine, T_R.id)[0] == "active"  # type: ignore[index]
    command.join(10)
    assert done == [0] and _row(owner_engine, T_R.id)[0] == "suspended"  # type: ignore[index]


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("args", [["set-tenant-status", str(T_R.id), "suspended"], ["tenants"]], ids=["status", "tenants"])
@pytest.mark.parametrize("held", [_in_the_gate, _on_the_row])
def test_a_lock_that_is_never_free_ends_the_command(
    app_engine: Engine, owner_engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], args: list[str],
    held: object,
) -> None:  # fmt: skip
    assert seed.LOCK_SECONDS == 10
    monkeypatch.setattr(seed, "LOCK_SECONDS", 1)
    before = _state(owner_engine)
    capsys.readouterr()
    with held(app_engine):  # type: ignore[operator]
        holder = _holder(owner_engine)
        start = time.monotonic()
        assert seed.main(args) == 2
        assert 0.9 < time.monotonic() - start < 5
        said = capsys.readouterr()
        [hint] = [text for text in said.err.splitlines() if text.startswith("seed: to be sure, start this command again and, while")]
        with owner_engine.connect() as c:
            assert c.exec_driver_sql(hint[hint.index("SELECT ") :]).all() == []  # it waits for nobody now
        [named] = [text for text in said.err.splitlines() if text.startswith("seed: in the way ")]
        if held is _in_the_gate:
            found = re.fullmatch(rf"seed: in the way since before (\S+ \S+) UTC: pid {holder}, role revenueos_app, program \S+", named)
            assert found, named
            assert 0.9 < (datetime.now(UTC) - datetime.fromisoformat(found[1] + "+00:00")).total_seconds() < 8
        else:  # a lock on a row can be one that is in nobody's way
            assert re.fullmatch(rf"seed: in the way may be: pid {holder}, role revenueos_app, program \S+", named), named
        assert "seed: this command ends no other session." in said.err
        with app_engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE pid = :p"), {"p": holder}).scalar_one() == 1
    assert said.out == ""
    [line] = [text for text in said.err.splitlines() if text.startswith("seed_refused:")]
    assert line.startswith(f"seed_refused:busy tenant R {T_R.id} was not changed, nothing was stored: ")
    assert "a lock was not free within 1 s. Try again." in line
    assert "Traceback" not in said.err and _state(owner_engine) == before
    assert seed.main(args) == 0  # the same command again


@pytest.mark.usefixtures("here")
def test_who_came_later_is_not_named_for_sure(app_engine: Engine, owner_engine: Engine) -> None:
    asked = datetime(2026, 1, 2, tzinfo=UTC)
    assert seed._in_the_way(owner_engine, T_R, (), asked)[0] == "nobody has the lock any more"
    with _in_the_gate(app_engine):
        assert seed._in_the_way(owner_engine, T_R, ("9/9",), asked)[0].startswith("in the way may be: pid ")


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("held", [_in_the_gate, _on_the_row])
def test_the_printed_query_names_exactly_who_is_in_the_way(
    app_engine: Engine, owner_engine: Engine, capsys: pytest.CaptureFixture[str], held: object
) -> None:
    """Beside the holder there is a session with a key lock, as every insert that points to the tenant has it. It blocks nobody."""
    query = seed._in_the_way(owner_engine, T_R, (), datetime.now(UTC))[1]
    query = query[query.index("SELECT ") :]
    done: list[int] = []
    command = threading.Thread(target=lambda: done.append(seed.main(["set-tenant-status", str(T_R.id), "suspended"])), daemon=True)
    looking = owner_engine.execution_options(isolation_level="AUTOCOMMIT")  # a transaction would see the sessions of its first look
    with held(app_engine), tenant_transaction(app_engine, T_R.id) as bystander, looking.connect() as c:  # type: ignore[operator]
        bystander.execute(BOUND)
        bystander.execute(text("SELECT 1 FROM tenants FOR KEY SHARE"))
        beside = bystander.execute(text("SELECT pg_backend_pid()")).scalar_one()
        everybody = {r.pid for r in seed._holders(c, T_R).values()}
        [holder] = everybody - {beside}
        command.start()
        for _ in range(50):
            if rows := c.exec_driver_sql(query).mappings().all():
                break
            time.sleep(0.1)
        assert beside in everybody and [r["pid"] for r in rows] == [holder] and command.is_alive()
        said = seed._in_the_way(owner_engine, T_R, seed._holders(c, T_R), datetime.now(UTC))
        assert not any(f"pid {beside}," in line and "since before" in line for line in said)
    command.join(10)
    assert done == [0]


@pytest.mark.usefixtures("here")
def test_a_session_with_gate_and_row_is_there_with_its_gate(app_engine: Engine, owner_engine: Engine) -> None:
    with tenant_transaction(app_engine, T_R.id) as c, owner_engine.connect() as looking:
        share_tenant(c, T_R.id)
        assert [r.locktype for r in seed._holders(looking, T_R).values()] == ["advisory"]


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("args", [["set-tenant-status", str(T_R.id), "suspended"], ["tenants"]], ids=["status", "tenants"])
def test_the_command_has_the_gate_before_it_asks_for_the_row(app_engine: Engine, owner_engine: Engine, args: list[str]) -> None:
    """The order that keeps effect and command from waiting for each other."""
    done: list[int] = []
    command = threading.Thread(target=lambda: done.append(seed.main(args)), daemon=True)
    sql = text("SELECT mode, granted FROM pg_locks WHERE locktype = 'advisory' AND classid = CAST(:c AS oid) AND objid = CAST(:k AS oid)")
    seen: list[tuple[str, bool]] = []
    with _on_the_row(app_engine), owner_engine.connect() as c:
        command.start()
        for _ in range(50):
            seen = [(m, g) for m, g in c.execute(sql, {"c": TENANT.lock_class, "k": lock_key(T_R.id) % 2**32})]
            if seen:
                break
            time.sleep(0.1)
        time.sleep(0.5)
        assert command.is_alive() and seen == [("ExclusiveLock", True)]
    command.join(10)
    assert done == [0]


WAITING = """SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND classid = CAST(:c AS oid) AND objid = CAST(:k AS oid) AND NOT granted"""


def _waiting(owner: Engine) -> list[int]:
    with owner.connect() as c:
        return list(c.execute(text(WAITING), {"c": TENANT.lock_class, "k": lock_key(T_R.id) % 2**32}).scalars())


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("end", ["SIGINT", "SIGTERM", "SIGKILL", "connection"])
def test_a_command_that_ends_while_it_waits_stored_nothing(app_engine: Engine, owner_engine: Engine, end: str) -> None:
    """The real program. It says that nothing was stored; after SIGKILL it cannot, and the same is true."""
    before = _state(owner_engine)
    command = [sys.executable, "-m", "revenueos_persistence.seed", "set-tenant-status", str(T_R.id), "suspended"]
    with _in_the_gate(app_engine):
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
            for _ in range(80):
                if waiting := _waiting(owner_engine):
                    break
                time.sleep(0.1)
            [session] = waiting
            if end == "connection":
                with owner_engine.connect() as c:
                    assert c.execute(text("SELECT pg_terminate_backend(:p)"), {"p": session}).scalar_one()
            else:
                p.send_signal(signal.Signals[end])
            out, err = p.communicate(timeout=8)
        assert out == ""
        if end == "SIGKILL":
            assert (p.returncode, err) == (-signal.SIGKILL, "")
            # Its session on the server does not notice that. It waits on, and leaves the queue when its own limit is over.
            killed = time.monotonic()
            assert _waiting(owner_engine) == [session]
            while _waiting(owner_engine) and time.monotonic() - killed < 20:
                time.sleep(0.1)
            assert time.monotonic() - killed < seed.LOCK_SECONDS + 1
        else:
            reason = "database" if end == "connection" else "stopped"
            assert p.returncode == 2, err
            assert err.startswith(f"seed_refused:{reason} tenant R {T_R.id} was not changed, nothing was stored: "), err
            assert len(err.splitlines()) == 1
    assert _waiting(owner_engine) == []
    time.sleep(0.5)
    assert _state(owner_engine) == before


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("error", [KeyboardInterrupt(), OperationalError("COMMIT", {}, Exception("gone"))], ids=["stopped", "database"])
def test_an_end_during_the_commit_is_not_called_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], error: BaseException
) -> None:
    @contextmanager
    def ends_badly(engine: Engine, tenant_id: uuid.UUID) -> Iterator[Connection]:
        with tenant_transaction(engine, tenant_id) as c:
            yield c
        raise error

    monkeypatch.setattr(seed, "tenant_transaction", ends_badly)
    capsys.readouterr()
    assert seed.main(["set-tenant-status", str(T_R.id), "suspended"]) == 3
    said = capsys.readouterr()
    assert said.out == "" and said.err.startswith(f"seed_unclear:commit tenant R {T_R.id}: ")
    assert "Look at the status" in said.err and "not changed" not in said.err
