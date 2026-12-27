"""S02-SEC-12, -14, -15, -19 (``env.py``), -51 and the MUTATION half of S02-SEC-01, -04, -05, -06, -11 (list section 7 rule 6).

Everything here runs on a second, empty, throwaway cluster (``tests/fixtures/s02_scratch.sh``, own project,
removed afterwards). Set-up, mutations and evidence are operator SQL inside the container; this process connects
only as the app, relay and purge role. The steps under test are the real ``revenueos-migrate`` and
``infra/local/s02-operator.sh``.

Constraints and policies are dropped here and nowhere else (S02_SECURITY_REVIEW section 15.1). Every mutation test shows
that its row passes on the reviewed schema and that the same row fails once the control is gone.

The product runs at the newest schema (0004 since S03). So the downgrade and every mutation start there, and a downgrade to
0002 goes through each later migration. The upgrade rows stop at 0003 on purpose: that step is what they test.

S02-SEC-12 (e), the purge command's own startup refusal, is in ``test_s02_processes.py``.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from security._db import run
from security._rows import build_row
from security._scratch import HEAD, S01, S02, TA, TB, Database, scratch_cluster
from security._s02 import (
    ENVELOPE, S02_GRANTS, S02_ROLE_POLICIES, live_grants, live_policies, pinned_problems, rolled_back,
)
from security._s02_checks import (
    CONSUMER, DENIED, FOREIGN_KEY, PUBLISH, QUARANTINE, cannot_publish_without_receipt, expect, published_row_is_out_of_reach,
    purge_reaches_expired_rows_only, quarantined_row_is_frozen,
)

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
SHARED_COLUMNS = ", ".join(ENVELOPE)


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


@pytest.fixture(scope="module")
def scratch():
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def s01(scratch) -> Database:
    """Schema 0002 with content. Used as a template only."""
    return scratch.new().make_s01()


@pytest.fixture(scope="module")
def s02(scratch, s01) -> Database:
    """Schema 0003 and step B on top of ``s01``. Used as a template only."""
    return scratch.new(s01.name).make_s02()


@pytest.fixture(scope="module")
def head(scratch, s01) -> Database:
    """The newest schema and every operator step on top of ``s01``. Used as a template only."""
    return scratch.new(s01.name).make_head()


# ---------------------------------------------------------------------------
# S02-SEC-14
# ---------------------------------------------------------------------------
@sec(14)
def test_upgrade_copies_every_event_and_leaves_nothing_temporary(scratch, s01, s02) -> None:
    """S02-SEC-14 (D-30): on S01 rows of two tenants the ledger equals the outbox row for row."""
    assert s02.version() == S02
    same = (f"SELECT count(*) FROM (SELECT {SHARED_COLUMNS} FROM %s EXCEPT SELECT {SHARED_COLUMNS} FROM %s) d")
    assert s02.one("SELECT count(*) || '/' || count(DISTINCT tenant_id) FROM domain_events") == "2/2"
    assert (s02.one(same % ("outbox_events", "domain_events")), s02.one(same % ("domain_events", "outbox_events"))) == ("0", "0")
    assert s02.leftovers() == []
    assert live_grants(s02) == S02_GRANTS
    assert live_policies(s02) >= S02_ROLE_POLICIES


@sec(14)
def test_upgrade_of_a_blank_database(scratch) -> None:
    """S02-SEC-14: blank database, from nothing to 0003, and on to the newest schema."""
    db = scratch.new()
    db.before_migration()
    for target, version in ((S02, S02), ("head", HEAD)):
        p = db.migrate("upgrade", target)
        assert p.returncode == 0, p.stderr[-600:]
        assert (db.version(), db.leftovers()) == (version, [])


@sec(14)
def test_upgrade_without_the_copy_policies_fails(scratch, s01) -> None:
    """S02-SEC-14 (N-19, OQ-5): FORCE RLS hides the rows from the owner; a missed row must stop the migration."""
    db = scratch.new(s01.name)
    p = scratch.call("migrate-no-copy-policies", db.name)
    assert p.returncode != 0 and "m0003_all_copied" in p.stderr, p.stderr[-600:]
    assert (db.version(), db.leftovers(), db.s02_objects()) == (S01, [], [])


@sec(14)
def test_upgrade_with_a_published_s01_row_stops(scratch, s01) -> None:
    """S02-SEC-14 (SR-84, N-46): no receipt is invented."""
    db = scratch.new(s01.name)
    db.sql(f"UPDATE outbox_events SET published_at = now() WHERE tenant_id = '{TB}';")
    p = db.migrate("upgrade", S02)
    assert p.returncode != 0 and "outbox_events_published_needs_receipt" in p.stderr, p.stderr[-600:]
    assert "CheckViolation" in p.stderr
    assert (db.version(), db.leftovers(), db.s02_objects()) == (S01, [], [])


# ---------------------------------------------------------------------------
# S02-SEC-15
# ---------------------------------------------------------------------------
def _obstacle(db: Database, which: str) -> str:
    """Make one S02 fact; return the guard that must name it."""
    goal, event = db.sql(f"SELECT aggregate_id, id FROM outbox_events WHERE tenant_id = '{TB}'")[0]
    if which == "audit":
        db.insert("audit_log", build_row("audit_log", TB))
        return "m0003_down_audit_empty"
    if which == "inbox":
        db.insert("consumer_inbox", build_row("consumer_inbox", TB, {"domain_events": uuid.UUID(event)}))
        return "m0003_down_inbox_empty"
    if which == "quarantine":
        relay = db.connect("relay")
        try:
            expect(run(relay, QUARANTINE, {"id": event}), rowcount=1, what="relay quarantines")
        finally:
            relay.close()
        return "m0003_down_no_quarantine"
    if which == "goal":
        db.sql(f"UPDATE goals SET status = 'cancelled', row_version = 2, status_entered_at = now() WHERE id = '{goal}';")
        return "m0003_down_no_goal_moved"
    db.insert("goal_requests", build_row("goal_requests", TB, {"goals": uuid.UUID(goal)}) | {"response_status": 200})
    return "goal_requests_response_status_check"


@sec(15)
@pytest.mark.parametrize("which", ["audit", "inbox", "quarantine", "goal", "command-key"])
def test_downgrade_refuses_to_lose_a_record(scratch, head, which) -> None:
    """S02-SEC-15 (D-32, D-49, N-47): one obstacle at a time; the whole way down to 0002 is one transaction,
    so everything stays at the newest schema, grants included."""
    db = scratch.new(head.name)
    guard = _obstacle(db, which)
    p = db.migrate("downgrade", S01)
    assert p.returncode != 0 and guard in p.stderr, p.stderr[-600:]
    assert (db.version(), db.leftovers()) == (HEAD, [])
    assert pinned_problems(db) == []


@sec(15)
@sec(12)
def test_clean_downgrade_takes_every_right_away(scratch, head) -> None:
    """S02-SEC-15 and S02-SEC-12 (a), (d) (SR-77, N-41): back to 0002 with no S02 or S03 right left; a purge deletes nothing;
    a grant put back by hand is refused by both steps; upgrade and step B then work again."""
    db = scratch.new(head.name)
    p = db.migrate("downgrade", S01)
    assert p.returncode == 0, p.stderr[-600:]
    assert (db.version(), db.leftovers(), db.s02_objects()) == (S01, [], [])
    purge = db.connect("purge")
    try:
        for context in (None, TA, TB):
            with rolled_back(purge, context):
                expect(run(purge, "DELETE FROM goal_requests"), sqlstate=DENIED, what=f"purge at 0002 (context {context})")
    finally:
        purge.close()

    db.sql("GRANT DELETE ON goal_requests TO revenueos_purge;")
    a, b = db.step("step-a"), db.step("step-b")
    assert a.returncode != 0 and "step A refused" in a.stderr, a.stderr[-400:]
    assert b.returncode != 0 and "step B refused" in b.stderr, b.stderr[-400:]
    db.sql("REVOKE DELETE ON goal_requests FROM revenueos_purge;")

    db.before_migration()
    db.make_head()
    assert pinned_problems(db) == []


# ---------------------------------------------------------------------------
# S02-SEC-12 (b), (c)
# ---------------------------------------------------------------------------
PURGE_GRANT = "SELECT has_table_privilege('revenueos_purge', 'goal_requests', 'DELETE')"


@sec(12)
def test_step_b_before_the_migration_grants_nothing(scratch, s01) -> None:
    """S02-SEC-12 (b) (SR-77, N-41)."""
    db = scratch.new(s01.name)
    p = db.step("step-b")
    assert p.returncode != 0 and "step B refused" in p.stderr, p.stderr[-400:]
    assert db.one(PURGE_GRANT) == "f"


@sec(12)
@pytest.mark.parametrize(
    "change",
    ["ALTER POLICY goal_requests_purge ON goal_requests USING (true)",
     "ALTER POLICY goal_requests_purge_limit ON goal_requests USING (true)",
     "ALTER POLICY goal_requests_purge_limit ON goal_requests USING (expires_at <= now() + interval '7 days')",
     "ALTER POLICY goal_requests_purge ON goal_requests TO PUBLIC",
     "DROP POLICY goal_requests_purge_limit ON goal_requests",
     "DROP POLICY goal_requests_purge ON goal_requests"],
)
def test_step_b_refuses_an_altered_policy(scratch, head, change) -> None:
    """S02-SEC-12 (c) (N-44): refused, and no grant is made."""
    db = scratch.new(head.name)
    db.sql(f"REVOKE DELETE ON goal_requests FROM revenueos_purge; {change};")
    p = db.step("step-b")
    assert p.returncode != 0 and "step B refused" in p.stderr, p.stderr[-400:]
    assert db.one(PURGE_GRANT) == "f"


# ---------------------------------------------------------------------------
# S02-SEC-19: env.py and the two target roles
# ---------------------------------------------------------------------------
def _roles_image(db: Database) -> list[list[list[str]]]:
    return [db.sql("SELECT rolname, rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolconnlimit "
                   "FROM pg_roles WHERE rolname LIKE 'revenueos%' ORDER BY 1"),
            db.sql("SELECT roleid::regrole, member::regrole FROM pg_auth_members ORDER BY 1, 2")]


# id: (give, take, the word that names the fault)
_UNSAFE = {
    "superuser": ("ALTER ROLE {r} SUPERUSER;", "ALTER ROLE {r} NOSUPERUSER;", "superuser"),
    "bypassrls": ("ALTER ROLE {r} BYPASSRLS;", "ALTER ROLE {r} NOBYPASSRLS;", "bypassrls"),
    "member-of-owner": ("GRANT revenueos_owner TO {r};", "REVOKE revenueos_owner FROM {r};", "member"),
    "member-of-owner-indirect": (
        "CREATE ROLE qa_middle NOLOGIN; GRANT revenueos_owner TO qa_middle; GRANT qa_middle TO {r};", "DROP ROLE qa_middle;", "member"),
    "member-of-unrelated-role": ("CREATE ROLE qa_group NOLOGIN; GRANT qa_group TO {r};", "DROP ROLE qa_group;", "member"),
}


@sec(19)
@pytest.mark.parametrize(
    ("role", "fault"),
    [pytest.param(r, f, id=f"{r.removeprefix('revenueos_')}-{f}") for r in ("revenueos_relay", "revenueos_purge") for f in _UNSAFE]
    + [pytest.param("revenueos_app", "member-of-owner", id="app-member-of-owner")],
)
def test_migration_refuses_an_unsafe_target_role(scratch, s01, role, fault) -> None:
    """S02-SEC-19 (DB design 1.5): ``env.py`` refuses to upgrade while a role that gets rights could get round row level
    security, names role and fault, and changes nothing. With the fault gone the same command works."""
    give, take, named = _UNSAFE[fault]
    db = scratch.new(s01.name)
    db.sql(give.format(r=role))
    try:
        roles = _roles_image(db)
        p = db.migrate("upgrade", S02)
        after = (db.version(), db.leftovers(), db.s02_objects(), _roles_image(db))
    finally:
        db.sql(take.format(r=role))
    assert after == (S01, [], [], roles), (p.returncode, after)
    assert p.returncode != 0 and role in p.stderr and named in p.stderr, p.stderr[-400:]
    if fault == "member-of-owner":  # control; one per role is enough
        assert db.migrate("upgrade", S02).returncode == 0


# ---------------------------------------------------------------------------
# Mutations: the checks of tests/security/_s02_checks.py must notice a missing control
# ---------------------------------------------------------------------------
def _publish_committed(db: Database, event: str, tenant: uuid.UUID) -> None:
    db.insert("consumer_inbox", build_row("consumer_inbox", tenant, {"domain_events": uuid.UUID(event)}) | {"consumer": CONSUMER})
    relay = db.connect("relay")
    try:
        expect(run(relay, PUBLISH, {"id": event, "consumer": CONSUMER}), rowcount=1, what="setup: publish")
    finally:
        relay.close()


def _events(db: Database) -> dict[uuid.UUID, str]:
    return {uuid.UUID(t): e for t, e in db.sql("SELECT tenant_id, id FROM outbox_events")}


OPEN_RELAY = (
    "ALTER POLICY outbox_events_relay ON outbox_events USING (true) WITH CHECK (true); "
    "DROP POLICY outbox_events_relay_limit ON outbox_events;"
)


@pytest.mark.parametrize(
    ("row", "mutation"),
    [pytest.param(4, OPEN_RELAY, marks=sec(4), id="04-relay-sees-published-rows"),
     pytest.param(4, "DROP POLICY outbox_events_relay_limit ON outbox_events;", marks=sec(4), id="04-relay-limit-dropped"),
     pytest.param(5, "DROP POLICY outbox_events_relay_no_release ON outbox_events;", marks=sec(5), id="05-release-allowed"),
     pytest.param(6, "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk;", marks=sec(6), id="06-receipt-fk"),
     pytest.param(6, "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_published_needs_receipt;", marks=sec(6),
                  id="06-receipt-check")],
)
def test_relay_checks_notice_a_removed_control(scratch, head, row, mutation) -> None:
    """MUT of S02-SEC-04, -05, -06: the check passes on the reviewed schema and fails on the mutated one."""
    db = scratch.new(head.name)
    events = _events(db)
    if row == 4:
        _publish_committed(db, events[TA], TA)

    def check() -> None:
        relay = db.connect("relay")
        try:
            if row == 4:
                published_row_is_out_of_reach(relay, events[TA], TA)
            elif row == 5:
                quarantined_row_is_frozen(relay, events[TA], TA)
            else:
                cannot_publish_without_receipt(relay, events[TA], events[TB], TA, TB)
        finally:
            relay.close()

    check()
    db.sql(mutation)
    # Without the limit alone, only the tenant's context shows the hole (finding F1): there the tenant policy lets the row in.
    seen_in = f"context {TA}" if mutation.startswith("DROP POLICY outbox_events_relay_limit") else None
    with pytest.raises(AssertionError, match=seen_in):
        check()


_DROP_LIMIT = "DROP POLICY goal_requests_purge_limit ON goal_requests;"


@sec(11)
@pytest.mark.parametrize(
    ("mutation", "seen_in"),
    [pytest.param(f"DROP POLICY goal_requests_purge ON goal_requests; {_DROP_LIMIT}", None, id="both-dropped"),
     pytest.param(_DROP_LIMIT, f"context {TA}", id="limit-dropped")],
)
def test_purge_check_notices_removed_policies(scratch, head, mutation, seen_in) -> None:
    """MUT of S02-SEC-11 (SR-77): without the limit, the purge role in a tenant's context reaches live keys."""
    db = scratch.new(head.name)
    for tenant in (TA, TB):
        db.goal(tenant, ledger=True, key_age_days=8)

    def counts() -> tuple[int, int]:
        return tuple(int(x) for x in db.sql(  # type: ignore[return-value]
            "SELECT count(*) FILTER (WHERE expires_at <= now()), count(*) FILTER (WHERE expires_at > now()) FROM goal_requests")[0])

    def check() -> None:
        purge = db.connect("purge")
        try:
            purge_reaches_expired_rows_only(purge, counts, TA)
        finally:
            purge.close()

    check()
    db.sql(mutation)
    with pytest.raises(AssertionError, match=seen_in):
        check()


@sec(1)
@pytest.mark.parametrize(
    ("mutation", "names"),
    [("GRANT SELECT (payload) ON outbox_events TO revenueos_relay", "payload"),
     ("GRANT SELECT ON goals TO revenueos_relay", "goals"),
     ("GRANT UPDATE ON goals TO revenueos_app", "goals"),
     ("GRANT SELECT ON audit_log TO revenueos_app", "audit_log"),
     ("GRANT SELECT ON tenants TO PUBLIC", "tenants"),
     ("REVOKE UPDATE (attempts) ON outbox_events FROM revenueos_relay", "attempts"),
     ("CREATE POLICY extra ON audit_log FOR SELECT TO revenueos_relay USING (true)", "extra"),
     ("DROP POLICY goal_requests_purge_limit ON goal_requests", "goal_requests_purge_limit"),
     ("DROP POLICY goal_requests_purge ON goal_requests", "goal_requests_purge"),
     ("ALTER POLICY outbox_events_relay_limit ON outbox_events USING (true)", "outbox_events_relay_limit"),
     ("ALTER POLICY goals_tenant_isolation ON goals USING (true)", "goals_tenant_isolation"),
     ("DROP POLICY outbox_events_relay_bounded_wait ON outbox_events", "outbox_events_relay_bounded_wait"),
     ("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk", "outbox_events_receipt_fk"),
     ("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_published_needs_receipt", "outbox_events_published_needs_receipt")],
)
def test_pinned_catalog_names_each_change(scratch, head, mutation, names) -> None:
    """MUT of S02-SEC-01 (N-16, SR-86): each single change gives a finding that names the object."""
    db = scratch.new(head.name)
    assert pinned_problems(db) == []
    db.sql(f"{mutation};")
    problems = pinned_problems(db)
    assert problems and all(names in p for p in problems), problems


# ---------------------------------------------------------------------------
# S02-SEC-51, operator check
# ---------------------------------------------------------------------------
@sec(51)
def test_both_checks_name_every_held_event(scratch, head) -> None:
    """S02-SEC-51 (SR-85, N-51), operator check and inspector check: each finding carries its event and tenant id; a clean database has none."""
    db = scratch.new(head.name)
    clean = db.step("check-events")
    assert clean.returncode == 0 and " 0 finding(s)" in clean.stdout, clean.stdout + clean.stderr[-300:]
    waiting = _events(db)
    _, old = db.goal(TB, ledger=True)
    db.sql(f"UPDATE outbox_events SET occurred_at = now() - interval '61 minutes' WHERE id = '{old}';")
    relay = db.connect("relay")
    try:
        expect(run(relay, QUARANTINE, {"id": waiting[TA]}), rowcount=1, what="relay quarantines")
    finally:
        relay.close()
    p = db.step("check-events")
    assert p.returncode == 3, (p.returncode, p.stderr[-300:])
    found = {tuple(line.split()[2:5]) for line in p.stdout.splitlines() if line.startswith("HELD EVENT")}
    assert found == {
        ("quarantined", f"event_id={waiting[TA]}", f"tenant_id={TA}"),
        ("waiting_too_long", f"event_id={old}", f"tenant_id={TB}"),
    }
    scratch.ok("inspector", db.name)
    text = Path("packages/persistence/src/revenueos_persistence/sql/held_events.sql")
    query = (Path(__file__).resolve().parents[2] / text).read_text(encoding="utf-8").replace(":limit_seconds", "3600")
    inspector = db.connect("inspector")
    try:
        rows = inspector.execute(query).fetchall()
    finally:
        inspector.close()
    assert {(finding, f"event_id={event}", f"tenant_id={tenant}") for event, tenant, finding, _age in rows} == found


@sec(51)
def test_suppressed_event_is_impossible_then_found(scratch, head) -> None:
    """S02-SEC-51 (SR-84, N-49): with the receipt key in place an event cannot be marked published without its inbox
    row, and the operator check is clean. Without the key the suppression works, and the same check names the event."""
    db = scratch.new(head.name)
    event = _events(db)[TA]

    def suppress():
        relay = db.connect("relay")
        try:
            return run(relay, PUBLISH, {"id": event, "consumer": CONSUMER})
        finally:
            relay.close()

    expect(suppress(), sqlstate=FOREIGN_KEY, what="suppress with the receipt key")
    clean = db.step("check-events")
    assert clean.returncode == 0 and " 0 finding(s)" in clean.stdout, clean.stdout + clean.stderr[-300:]
    db.sql("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk;")
    expect(suppress(), rowcount=1, what="suppress without the receipt key")
    p = db.step("check-events")
    held = [line.split()[2:5] for line in p.stdout.splitlines() if line.startswith("HELD EVENT")]
    assert (p.returncode, held) == (3, [["published_without_inbox_row", f"event_id={event}", f"tenant_id={TA}"]])


@pytest.mark.parametrize("port", ["55432", "55433", "8000", "8001", "58000", "80", "70000", "", "x"])
def test_scratch_script_refuses_reserved_ports(port) -> None:
    """S02_SECURITY_REVIEW section 15.2: refused with exit 2. The command given does not exist, so
    a missing refusal would end in "unknown command" and never start a cluster."""
    env = {"PATH": os.environ["PATH"], "REVENUEOS_FI_PROJECT": os.environ["REVENUEOS_FI_PROJECT"], "REVENUEOS_S02_SCRATCH_PORT": port}
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        names = ("CI", "GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "REVENUEOS_FI_ALLOW_CI")
        env |= {k: os.environ[k] for k in names if k in os.environ}
    p = subprocess.run([*shlex.split(os.environ["REVENUEOS_S02_SCRATCH_CMD"]), "status-none"], env=env, text=True, capture_output=True,
                       timeout=30)
    assert p.returncode == 2 and "refusing the port" in p.stderr, (p.returncode, p.stderr[-300:])


# -- SR-104: a parent named <x>-s02 has the state and volume of <x>'s scratch cluster ------------------
ROOT = Path(__file__).resolve().parents[2]


class FakeDocker:
    """Runs a fixture script with a ``docker`` that records its arguments and fails: nothing real is reached."""

    def __init__(self, tmp_path: Path) -> None:
        self.record, self.bin = tmp_path / "docker_calls", tmp_path / "bin"
        self.bin.mkdir()
        (self.bin / "docker").write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.record}"\nexit 1\n', encoding="utf-8")
        (self.bin / "docker").chmod(0o755)
        self.home = tmp_path

    def run(self, script: str, project: str, *args: str, slot: str | None = None) -> tuple[int, str, bool]:
        """(exit code, stderr, docker was called)"""
        self.record.unlink(missing_ok=True)
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "REVENUEOS_ENV": "test", "REVENUEOS_FI_PROJECT": project}
        env |= {} if slot is None else {"REVENUEOS_S02_SCRATCH_SLOT": slot}
        p = subprocess.run(["bash", str(ROOT / "tests" / "fixtures" / script), *args], env=env, input="SELECT 1;", text=True,
                           capture_output=True, timeout=30)
        return p.returncode, p.stderr, self.record.exists()


@pytest.fixture
def fake_docker(tmp_path) -> FakeDocker:
    return FakeDocker(tmp_path)


@pytest.mark.parametrize("project", ["revenueos-fi-s02", "revenueos-fi-qa-s02", "revenueos-fi-s02-qa"])
def test_no_parent_stack_may_be_named_s02(fake_docker, project) -> None:
    """SR-104: both scripts refuse the name before any Docker call, for every command."""
    for script, commands in (
        ("fi_stack.sh", ("up", "down", "pg-stop", "pg-start", "restart", "status")),
        ("s02_scratch.sh", ("up", "down", "sql s02_t1", "drop-s02-roles", "pg-kill", "pg-start", "monitor-before s02_t1", "temporal-up",
                            "temporal-kill", "temporal-down")),
    ):
        for command in commands:
            rc, err, called = fake_docker.run(script, project, *command.split())
            assert (rc, called) == (2, False) and f"refusing project '{project}'" in err, (script, command, rc, err[-300:])
    # control: only the whole segment is reserved
    rc, err, called = fake_docker.run("fi_stack.sh", "revenueos-fi-s02x", "up")
    assert (rc, called) == (2, True) and "docker daemon not reachable" in err, err[-300:]
    assert "unknown command" in fake_docker.run("s02_scratch.sh", "revenueos-fi-s02x", "status-none")[1]
    # the second cluster of one parent: the script adds the slot to the name, so only the known one is accepted
    for slot in ("x", "w10-x", "w10/..", "W10", " "):
        rc, err, called = fake_docker.run("s02_scratch.sh", "revenueos-fi-s02x", "down", slot=slot)
        assert (rc, called) == (2, False) and "REVENUEOS_S02_SCRATCH_SLOT must be unset or w10" in err, (slot, rc, err[-300:])
    assert "unknown command" in fake_docker.run("s02_scratch.sh", "revenueos-fi-s02x", "status-none", slot="w10")[1]


@pytest.fixture
def foreign_state() -> Iterator[tuple[str, Path]]:
    """(parent project, env file): a state directory under the name of that parent's scratch cluster. No real stack has it."""
    parent = f"revenueos-fi-qa{uuid.uuid4().hex[:8]}"
    env_file = ROOT / "build" / "fi" / f"{parent}-s02" / "compose.env"
    env_file.parent.mkdir(parents=True)
    try:
        yield parent, env_file
    finally:
        shutil.rmtree(env_file.parent, ignore_errors=True)


def test_scratch_script_refuses_the_state_of_another_script(fake_docker, foreign_state) -> None:
    """SR-104: ``fi_stack.sh`` wrote the env file, so no command of ``s02_scratch.sh`` uses or removes it."""
    parent, env_file = foreign_state
    for header in (f"# Throwaway credentials for the disposable {parent}-s02 stack (tests/fixtures/fi_stack.sh). Never commit.",
                   "# Throwaway credentials of revenueos-fi-s02 (tests/fixtures/s02_scratch.sh). Never commit.", ""):
        content = f"{header}\nPOSTGRES_HOST_PORT=56999\n"
        env_file.write_text(content, encoding="utf-8")
        for command in ("pg-kill", "pg-start", "sql s02_t1", "drop-s02-roles", "new s02_t1", "step-a s02_t1", "inspector s02_t1",
                        "drop-monitor-role", "monitor-before s02_t1", "temporal-up", "temporal-kill", "temporal-down",
                        "dsn app s02_t1", "down"):
            rc, err, called = fake_docker.run("s02_scratch.sh", parent, *command.split())
            assert (rc, called) == (2, False) and "was not written by s02_scratch.sh" in err, (command, rc, err[-300:])
            assert env_file.read_text(encoding="utf-8") == content
    # control: with its own header the same command gets as far as Docker
    env_file.write_text(f"# Throwaway credentials of {parent}-s02 (tests/fixtures/s02_scratch.sh). Never commit.\n", encoding="utf-8")
    rc, err, called = fake_docker.run("s02_scratch.sh", parent, "pg-kill")
    assert (rc, called) == (2, True) and "not killed" in err, err[-300:]


# ---------------------------------------------------------------------------
# Last: it removes the two roles from the whole cluster
# ---------------------------------------------------------------------------
@sec(14)
def test_upgrade_without_step_a_fails(scratch, s01) -> None:
    """S02-SEC-14 (N-18): an S01 database on a cluster where step A was never run."""
    db = scratch.new(s01.name)
    scratch.ok("drop-s02-roles")
    p = db.migrate("upgrade", S02)
    assert p.returncode != 0 and "target_role_missing" in p.stderr, p.stderr[-400:]
    assert (db.version(), db.leftovers()) == (S01, [])
    assert db.step("step-a").returncode == 0
    assert db.migrate("upgrade", S02).returncode == 0  # control: only step A was missing
