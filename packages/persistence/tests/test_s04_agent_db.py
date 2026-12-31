"""Migration 0005, the S04 operator step and the agent role, on a THROWAWAY stack.

Mechanics only; the S04-SEC rows are QA's (D-07). The negative cases come first. Design:
``docs/architecture/S04_PLANNER_DESIGN.md`` sections 5, 14 and 16; ruling: S04-ratified section 2; conditions:
SR-133, SR-142 (a) to (c), SR-122.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from conftest import INSERT_LEDGER, event_row, goal_row, seed_tenant
from revenueos_contracts import MODEL_CALL_LIMIT_SECONDS, RUN_SECONDS, SpendWindow, window_start_utc
from s04_testkit import (
    CLAIM,
    DENIED,
    HASH,
    KEY,
    POLICY,
    SAME_RUN,
    SETTLE,
    Refused,
    Run,
    add_call,
    add_run,
    add_texts,
    decision_columns,
    insert,
    new_goal,
    run_row,
    run_sql,
    settle,
)
from sqlalchemy import Engine, exc, text
from stack_testkit import (
    HEAD,
    IMAGE,
    LOCAL,
    LOCAL_VOLUME,
    REPO,
    ROLES,
    S03_HEAD,
    S04_OPERATOR,
    Stack,
    add_roles,
    fault,
    new_stack,
    role_faults,
    run_stubbed,
    stub_env,
)
from test_s03_monitor_db import as_monitor, content, every_column, s02_rows

from revenueos_persistence import assert_db_role_safe, rls_catalog_problems, role_catalog, seed, tenant_transaction
from revenueos_persistence.role_catalog import (
    ADVISORY_LOCKS,
    ADVISORY_RIGHTS,
    ADVISORY_UNLOCKS,
    AGENT_COLUMNS,
    AGENT_ROLE,
    MONITOR_COLUMNS,
    MONITOR_ROLE,
    catalog_differences,
    lock_rights_differences,
    role_differences,
)

GROUP = "s04test_group"
NEW_TABLES = ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions",
              "spend_days", "spend_months")  # fmt: skip


@pytest.fixture(scope="module")
def bare_stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    yield from new_stack(tmp_path_factory.mktemp("s04stack", numbered=True))


@pytest.fixture(scope="module")
def stack(bare_stack: Stack) -> Stack:
    add_roles(bare_stack)
    bare_stack.as_operator(f"CREATE ROLE {GROUP} NOLOGIN")
    return bare_stack


@pytest.fixture(scope="module")
def at_0004(stack: Stack) -> Stack:
    """Blank database at 0004. Only for the tests that change nothing, and before any that uses ``head``."""
    stack.reset(S03_HEAD)
    return stack


@pytest.fixture
def head(stack: Stack) -> Stack:
    """The database at head as it should be. Rows of other tests may be there: each test makes its own tenants."""
    with stack.engines["owner"].connect() as c:
        there = c.execute(text("SELECT to_regclass('public.alembic_version')")).scalar() is not None
        clean = there and stack.version() == HEAD and catalog_differences(c, purge_granted=True) == []
    if not clean:
        stack.ready()
    return stack


@pytest.fixture
def blank(stack: Stack) -> Stack:
    stack.ready()
    return stack


# ---- the operator step refuses ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "overrides", "reason"),
    [
        ("before-migration", {"REVENUEOS_AGENT_PASSWORD": None}, "REVENUEOS_AGENT_PASSWORD is not set"),
        ("before-migration", {"REVENUEOS_AGENT_PASSWORD": "short"}, "REVENUEOS_AGENT_PASSWORD must match"),
        ("before-migration", {"REVENUEOS_ENV": "staging"}, "local and test only"),
        ("before-migration", {"REVENUEOS_ENV": None}, "local and test only"),
        ("before-migration", {"COMPOSE_PROJECT_NAME": None}, "COMPOSE_PROJECT_NAME is not set"),
        ("after-migration", {"REVENUEOS_OPERATOR_DB": "x; drop"}, "not a safe name"),
        ("grant-all", {}, "unknown step"),
    ],
)
def test_operator_step_refuses_before_connecting(
    bare_stack: Stack, args: str, overrides: dict[str, str | None], reason: str
) -> None:
    r = bare_stack.s04(args, **overrides)
    assert r.returncode == 2 and reason in r.stderr


def test_help_says_when_the_step_may_run(bare_stack: Stack) -> None:
    r = bare_stack.s04("--help")
    assert r.returncode == 0 and "before the owner has approved the pull" in r.stdout


@pytest.fixture
def stub(tmp_path: Path) -> dict[str, str]:
    return stub_env(tmp_path, "agent")


DIRECT = (str(S04_OPERATOR), "before-migration")
WRAPPED = (str(LOCAL / "run-with-env.sh"), "--stack", "local", "--dsns", "s04-operator", "--", *DIRECT)


@pytest.mark.parametrize("said", [None, "", "no", "YES", "yes ", "1", "S03"])
@pytest.mark.parametrize("way", ["direct", "wrapper", "other project, same volume", "other name, same project"])
def test_the_owners_database_is_refused_without_the_owners_word(stub: dict[str, str], way: str, said: str | None) -> None:
    env = stub | ({} if said is None else {"REVENUEOS_S04_AGENT_APPROVED": said})
    if said == "S03":  # the word for another stage is not the word for this one
        env = stub | {"REVENUEOS_S03_MONITOR_APPROVED": "yes"}
    if way == "wrapper":
        r, calls = run_stubbed(env, *WRAPPED)
    elif way == "direct":
        r, calls = run_stubbed(env | {"COMPOSE_PROJECT_NAME": "revenueos-local"}, *DIRECT)
    else:
        facts = {"other project, same volume": f"another-project {LOCAL_VOLUME}", "other name, same project": "revenueos-local x"}
        r, calls = run_stubbed(env | {"COMPOSE_PROJECT_NAME": "another-project", "STUB_FACTS": facts[way]}, *DIRECT)
    assert r.returncode == 2 and r.stdout == "", r.stderr
    assert "approved the S04 pull request" in r.stderr and "REVENUEOS_S04_AGENT_APPROVED=yes infra/local/" in r.stderr
    assert not [c for c in calls if " exec " in c], "the database was reached"
    assert way not in ("direct", "wrapper") or calls == []


@pytest.mark.parametrize("facts", ["revenueos-local revenueos_local_pgdata", "revenueos-gate", ""])
def test_the_step_goes_on_with_the_owners_word_and_on_other_stacks(stub: dict[str, str], facts: str) -> None:
    """The proof that the refusal is the approval and nothing else: here the script does try the (stub) database."""
    local = facts.startswith("revenueos-local")
    env = stub | {"COMPOSE_PROJECT_NAME": "revenueos-local" if local else "revenueos-gate", "STUB_FACTS": facts}
    r, calls = run_stubbed(env | ({"REVENUEOS_S04_AGENT_APPROVED": "yes"} if local else {}), *DIRECT)
    assert r.returncode == 1 and "nothing was changed" in r.stderr
    assert [c for c in calls if " exec " in c]


@pytest.mark.parametrize("way", ["direct", "wrapper"])
def test_the_step_does_not_reach_the_database_of_another_folder(stub: dict[str, str], way: str) -> None:
    """SR-150: a second copy of the repository has the same local stack. Refused with the owner's word and the password there."""
    env = stub | {"REVENUEOS_S04_AGENT_APPROVED": "yes", "STUB_FACTS": "revenueos-local revenueos_local_pgdata", "STUB_FOLDER": "/another/copy/infra/local"}
    r, calls = run_stubbed(env | ({} if way == "wrapper" else {"COMPOSE_PROJECT_NAME": "revenueos-local"}), *(WRAPPED if way == "wrapper" else DIRECT))
    assert r.returncode == 2 and r.stdout == "", r.stderr
    assert r.stderr.startswith("s04-operator: refused, nothing was changed: the stack revenueos-local belongs to the folder /another/copy/infra/local,")
    assert len(calls) == 1 and calls[0].startswith("ps -a --filter "), "only the question whose stack it is"


RIGHTS_STEP = (str(S04_OPERATOR), "lock-rights")


@pytest.mark.parametrize("said", [{}, {"REVENUEOS_SR153_RIGHTS_APPROVED": "YES"}, {"REVENUEOS_S04_AGENT_APPROVED": "yes"}], ids=["no", "YES", "agent"])
@pytest.mark.parametrize("facts", [None, f"another-project {LOCAL_VOLUME}", "revenueos-local x"], ids=["direct", "same volume", "same project"])
def test_the_rights_step_is_refused_on_the_owners_database_without_its_own_word(
    stub: dict[str, str], facts: str | None, said: dict[str, str]
) -> None:
    where = {"COMPOSE_PROJECT_NAME": "revenueos-local"} if facts is None else {"COMPOSE_PROJECT_NAME": "another-project", "STUB_FACTS": facts}
    r, calls = run_stubbed(stub | where | said, *RIGHTS_STEP)
    assert r.returncode == 2 and r.stdout == "", r.stderr
    assert "the pull request of SR-153 is approved" in r.stderr and "REVENUEOS_SR153_RIGHTS_APPROVED=yes infra/local/" in r.stderr
    assert not [c for c in calls if " exec " in c], "the database was reached"


@pytest.mark.parametrize("facts", ["revenueos-local revenueos_local_pgdata", "revenueos-gate"])
def test_the_rights_step_goes_on_with_its_word_and_on_other_stacks(stub: dict[str, str], facts: str) -> None:
    local = facts.startswith("revenueos-local")
    env = stub | {"COMPOSE_PROJECT_NAME": facts.split()[0], "STUB_FACTS": facts} | ({"REVENUEOS_SR153_RIGHTS_APPROVED": "yes"} if local else {})
    r, calls = run_stubbed(env, *RIGHTS_STEP)
    assert r.returncode == 1 and "the rights to advisory locks are NOT as they must be there" in r.stderr
    assert [c for c in calls if " exec " in c]


def test_the_rights_step_does_not_reach_the_database_of_another_folder(stub: dict[str, str]) -> None:
    env = stub | {"REVENUEOS_SR153_RIGHTS_APPROVED": "yes", "COMPOSE_PROJECT_NAME": "revenueos-local",
                  "STUB_FACTS": "revenueos-local revenueos_local_pgdata", "STUB_FOLDER": "/another/copy/infra/local"}  # fmt: skip
    r, calls = run_stubbed(env, *RIGHTS_STEP)
    assert r.returncode == 2 and "belongs to the folder /another/copy/infra/local," in r.stderr and len(calls) == 1


def test_no_program_of_the_repository_gives_the_word_for_the_rights() -> None:
    listed = subprocess.run(
        ["git", "grep", "--untracked", "-lI", "REVENUEOS_SR153_RIGHTS_APPROVED", "--", ":!docs", ":!infra/local/.env"],
        cwd=REPO, capture_output=True, text=True, check=False,
    ).stdout.split()  # fmt: skip
    allowed = {"infra/local/s04-operator.sh", str(Path(__file__).relative_to(REPO)), "tests/ci/test_upgrade_local.py", "tests/ci/test_s03_source_checks.py"}
    assert "infra/local/s04-operator.sh" in listed and set(listed) <= allowed, set(listed) - allowed


def test_no_program_of_the_repository_gives_the_owners_word() -> None:
    word = "REVENUEOS_S04_AGENT_APPROVED"
    listed = subprocess.run(
        ["git", "grep", "--untracked", "-lI", word, "--", ":!docs", ":!infra/local/.env"],
        cwd=REPO, capture_output=True, text=True, check=False,
    ).stdout.split()  # fmt: skip
    # The script itself reads it and names it in its help; .env.example names it in a comment; this file tests it.
    allowed = {"infra/local/s04-operator.sh", "infra/local/.env.example", str(Path(__file__).relative_to(REPO))}
    # Tests that look for the word, or give it to a stand-in only (S04 review 24.2). Another file needs a new ruling.
    allowed |= {"tests/ci/test_s03_source_checks.py", "tests/ci/test_upgrade_local.py"}
    assert "infra/local/s04-operator.sh" in listed and set(listed) <= allowed, set(listed) - allowed
    for line in (LOCAL / ".env.example").read_text().splitlines():
        assert word not in line or line.startswith("#")


# ---- 0005 and the operator step refuse a wrong role ---------------------------------------------------

A = AGENT_ROLE
ROLE_FAULTS = role_faults(A, GROUP, limit=5, setting=("statement_timeout = 0", "statement_timeout = '15s'"))


@pytest.mark.parametrize("name", ROLE_FAULTS)
def test_migration_and_operator_refuse_a_wrong_role_and_change_nothing(at_0004: Stack, name: str) -> None:
    with fault(at_0004, ROLE_FAULTS[name]) as (operator_says, migration_says):
        before = at_0004.as_operator(IMAGE)
        up = at_0004.migrate("upgrade", "head")
        step = at_0004.s04("before-migration")
        after = at_0004.as_operator(IMAGE)
    assert up.returncode == 2 and up.stderr.startswith("migrate_refused:db_role"), up.stderr[-400:]
    assert f"'{A}' refused: " in up.stderr and migration_says in up.stderr
    assert step.returncode == 1 and operator_says in step.stderr, step.stderr
    assert after == before and before.startswith(S03_HEAD)


def test_without_the_role_the_database_stays_at_0004(at_0004: Stack) -> None:
    s = at_0004
    for db in ("revenueos", "revenueos_test"):
        psql = 'exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "DROP OWNED BY $2"'
        assert s.compose("exec", "-T", "postgres", "bash", "-c", psql, "_", db, A).returncode == 0
    s.as_operator(f"DROP ROLE {A}")
    try:
        before = s.as_operator(IMAGE)
        up = s.migrate("upgrade", "head")
        assert up.returncode == 2 and f"'{A}' refused: target_role_missing" in up.stderr
        assert s.as_operator(IMAGE) == before and s.version() == S03_HEAD
    finally:
        made = s.s04("before-migration")
    assert made.returncode == 0, made.stderr


def test_operator_step_refuses_a_privilege_given_too_early(at_0004: Stack) -> None:
    s = at_0004
    grants = ("SELECT (original_intent) ON goals", "DELETE ON audit_log", "UPDATE (status) ON goals")
    with s.engines["owner"].begin() as c:
        for g in grants:
            c.execute(text(f"GRANT {g} TO {A}"))
    try:
        r = s.s04("before-migration")
    finally:
        with s.engines["owner"].begin() as c:
            for g in grants:
                c.execute(text(f"REVOKE {g} FROM {A}"))
    assert r.returncode == 1
    for said in ("SELECT (original_intent) on goals", "DELETE on audit_log", "UPDATE (status) on goals"):
        assert said in r.stderr


def test_operator_step_refuses_a_write_right_after_the_migration(head: Stack) -> None:
    """After 0005 the column rights of the ruling are there, and the step can be repeated; a wider one is named."""
    before = head.as_operator(IMAGE)
    assert head.s04("before-migration").returncode == 0 and head.as_operator(IMAGE) == before
    for grant, said in (
        ("UPDATE (status) ON goals", "UPDATE (status) on goals"),
        ("SELECT ON model_calls", "SELECT on model_calls"),
        ("INSERT ON model_calls", "INSERT on model_calls"),
    ):
        with head.engines["owner"].begin() as c:
            c.execute(text(f"GRANT {grant} TO {A}"))
        try:
            r = head.s04("before-migration")
            check = head.s04("after-migration")
        finally:
            with head.engines["owner"].begin() as c:
                c.execute(text(f"REVOKE {grant} FROM {A}"))
        assert r.returncode == 1 and said in r.stderr, r.stderr
        assert check.returncode == 1 and f"unexpected grant: {A}" in check.stderr
        head.ready()  # a table-wide REVOKE takes the column rights away as well


def test_operator_step_sends_no_password_to_the_server(head: Stack) -> None:
    """SR-95: with every statement logged, the log holds a verifier and no password."""
    psql = ["exec", "-T", "postgres", "bash", "-c",
            'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "$1" -c "SELECT pg_reload_conf()"', "_"]  # fmt: skip
    assert head.compose(*psql, "ALTER SYSTEM SET log_statement = 'all'").returncode == 0
    try:
        time.sleep(0.5)  # the reload is asynchronous
        assert head.s04("before-migration").returncode == 0
    finally:
        assert head.compose(*psql, "ALTER SYSTEM RESET log_statement").returncode == 0
    logs = head.compose("logs", "--no-color", "postgres")
    assert f"ALTER ROLE {A} PASSWORD 'SCRAM-SHA-256$" in logs.stdout + logs.stderr  # the statement was logged
    assert not any(p in logs.stdout + logs.stderr for p in head.pw.values())
    with head.engines["agent"].connect() as c:
        assert c.execute(text("SELECT current_user")).scalar() == A


def test_operator_check_after_the_migration(head: Stack) -> None:
    """It names each difference, uses no connection string, and changes nothing."""
    clean = head.s04("after-migration", REVENUEOS_AGENT_PASSWORD=None)
    assert clean.returncode == 0 and "equal the reviewed catalog" in clean.stdout, clean.stderr
    for name in ("one connection more", "has a member"):
        with fault(head, ROLE_FAULTS[name]):
            assert f"role {A}: " in head.s04("after-migration").stderr
    assert head.s04("after-migration", REVENUEOS_OPERATOR_DB="no_such_database").returncode == 1


# ---- the rights, measured column by column (S04-SEC-15, SR-142 c) ------------------------------------------

Rights = set[tuple[str, str, str]]
APP_NEW_RIGHTS: dict[tuple[str, str], str] = {  # what the app role may write in the tables of 0005; it reads all of them
    ("agent_runs", "INSERT"): "tenant_id goal_id phase run_no agent agent_version model_id prompt_revision release_hash rights"
                              " estimate_minor day_start month_start",
    ("model_calls", "INSERT"): "tenant_id goal_id phase run_no claimed_by",
    ("usage_settlements", "INSERT"): "tenant_id goal_id phase run_no outcome reserved_minor charged_minor",
    ("goal_plans", "INSERT"): "tenant_id goal_id plan_no plan",
    ("tool_calls", "INSERT"): "tenant_id goal_id phase run_no tool arguments result",
    ("policy_decisions", "INSERT"): "tenant_id goal_id phase run_no decision_phase decision reason tool tier actor_type actor_id"
                                    " on_behalf_of policy_version arguments_hash",
    ("spend_days", "INSERT"): "tenant_id window_start",
    ("spend_days", "UPDATE"): "used_minor",
    ("spend_months", "INSERT"): "window_start",
    ("spend_months", "UPDATE"): "used_minor",
}  # fmt: skip


def measured(engine: Engine, columns: dict[str, list[str]]) -> tuple[Rights, int]:
    """What the role can do, found by trying each column. No row is touched: the right is checked before the first row."""
    may: Rights = set()
    tried = 0
    for table, names in columns.items():
        for column in names:
            for privilege, sql in (
                ("SELECT", f"SELECT {column} FROM {table} WHERE false"),
                ("INSERT", f"INSERT INTO {table} ({column}) SELECT NULL WHERE false"),
                ("UPDATE", f"UPDATE {table} SET {column} = DEFAULT WHERE false"),
            ):
                got = run_sql(engine, sql)
                assert got in (0, DENIED), (sql, got)
                tried += 1
                if got == 0:
                    may.add((table, column, privilege))
        for sql in (f"DELETE FROM {table} WHERE false", f"TRUNCATE {table}"):
            assert run_sql(engine, sql) == DENIED, sql
    return may, tried


def test_agent_and_monitor_have_the_rights_of_the_ruling_and_no_other(head: Stack) -> None:
    columns = every_column(head)
    total = 3 * sum(map(len, columns.values()))
    agent, tried = measured(head.engines["agent"], columns)
    assert tried == total and len(agent) == 48
    assert agent == {(t, c, p) for (t, p), names in AGENT_COLUMNS.items() for c in names}
    monitor, tried = measured(head.engines["monitor"], columns)
    assert tried == total and len(monitor) == 18 + 1 + 6 + 5
    assert monitor == {(t, c, "SELECT") for t, names in MONITOR_COLUMNS.items() for c in names}
    for name in ("relay", "purge"):
        may, _ = measured_new(head.engines[name], columns)
        assert may == set(), name


def measured_new(engine: Engine, columns: dict[str, list[str]]) -> tuple[Rights, int]:
    return measured(engine, {t: columns[t] for t in NEW_TABLES})


def test_the_app_role_adds_rows_and_changes_only_the_counters(head: Stack) -> None:
    """Runs, calls, settlements, plans, tool calls and decisions are append-only, and no time can be chosen that limits
    the agent role."""
    columns = every_column(head)
    may, _ = measured_new(head.engines["app"], columns)
    expected = {(t, c, p) for (t, p), names in APP_NEW_RIGHTS.items() for c in names.split()}
    assert may == expected | {(t, c, "SELECT") for t in NEW_TABLES for c in columns[t]}
    for table, column in (("agent_runs", "expires_at"), ("agent_runs", "created_at"), ("model_calls", "started_at"),
                          ("model_calls", "finished_at"), ("model_calls", "answer"), ("spend_months", "used_minor")):  # fmt: skip
        assert (table, column, "INSERT") not in may
    # tenants and goals: one right more, and one that nobody has
    old, _ = measured(head.engines["app"], {t: columns[t] for t in ("goals", "tenants")})
    assert {r for r in old if r[0] == "tenants" and r[2] != "SELECT"} == {("tenants", "effect_lock", "UPDATE")}
    assert ("goals", "requested_roles", "INSERT") in old and ("goals", "requested_roles", "UPDATE") not in old


def test_the_app_role_cannot_date_a_row(head: Stack) -> None:
    """SR-145: the same row is accepted without created_at, and refused with it, even with the true time."""
    app = head.engines["app"]
    task = add_run(head, new_goal(head, seed_tenant(head.engines["owner"]))._replace(phase="task:1:1"))
    add_call(head, task, finished=True)
    key = dict(zip(KEY, task, strict=True))
    for table, row in {
        "usage_settlements": key | {"outcome": "measured", "reserved_minor": 410, "charged_minor": 7},
        "goal_plans": {"tenant_id": task.tenant, "goal_id": task.goal, "plan_no": 1, "plan": "{}"},
        "tool_calls": key | {"tool": "read_goal_summary", "arguments": "{}", "result": "{}"},
        "policy_decisions": key | decision_columns(),
    }.items():
        assert run_sql(app, insert(table, row), row, task.tenant) == 1, table
        for at in (NOW, "DEFAULT", "now() - interval '1 day'"):
            dated = insert(table, row).replace(") VALUES (", ", created_at) VALUES (")[:-1] + f", {at})"
            assert run_sql(app, dated, row, task.tenant) == DENIED, (table, at)


def test_the_agent_can_do_nothing_else(head: Stack) -> None:
    agent = head.engines["agent"]
    run = add_run(head, new_goal(head, seed_tenant(head.engines["owner"])))
    for table in every_column(head):
        for sql in (f"SELECT * FROM {table}", f"COPY {table} TO STDOUT", f"LOCK TABLE {table} IN EXCLUSIVE MODE"):
            assert run_sql(agent, sql, tenant=run.tenant) == DENIED, sql
    for sql in (
        "SELECT id FROM goals FOR UPDATE",
        "SELECT id FROM tenants FOR SHARE",
        "CREATE TABLE x (a int)",
        "CREATE TEMP TABLE x (a int)",
        "CREATE FUNCTION f() RETURNS int LANGUAGE sql AS 'SELECT 1'",
        "CREATE SCHEMA x",
        *(f"SET ROLE {ROLES[name]}" for name in ("owner", "app", "relay", "purge", "monitor")),
    ):
        assert run_sql(agent, sql, tenant=run.tenant) == DENIED, sql
    run_sql(agent, f"GRANT SELECT (id) ON goals TO {GROUP}", commit=True)  # a warning only: "no privileges were granted"
    assert head.as_operator(f"SELECT has_any_column_privilege('{GROUP}', 'goals', 'SELECT')").strip() == "f"
    with agent.connect() as c:
        assert_db_role_safe(c, migration_role="revenueos_owner")
        assert role_differences(c, A) == []
        shown = {n: c.execute(text(f"SHOW {n}")).scalar_one() for n in ("statement_timeout", "lock_timeout")}
    assert shown == {"statement_timeout": "15s", "lock_timeout": "5s"}


def test_the_agent_gets_five_connections(head: Stack) -> None:
    held = [head.engines["agent"].connect() for _ in range(5)]
    try:
        with pytest.raises(exc.OperationalError, match="too many connections for role"):
            head.engines["agent"].connect()
    finally:
        for c in held:
            c.close()


# ---- which rows the agent sees (SR-133) --------------------------------------------------------------------

TASK = {"phase": "task:1:1", "no": 1}
OF_THE_GOAL = {
    "agent_runs": "goal_id", "goals": "id", "goal_plans": "goal_id", "tool_calls": "goal_id",
}  # fmt: skip


def seen(stack: Stack, run: Run, tenant: uuid.UUID | None) -> dict[str, int | Refused]:
    agent = stack.engines["agent"]
    out = {t: run_sql(agent, f"SELECT {c} FROM {t} WHERE {c} = :g", {"g": run.goal}, tenant) for t, c in OF_THE_GOAL.items()}
    return out | {"tenants": run_sql(agent, "SELECT status FROM tenants WHERE id = :t", {"t": run.tenant}, tenant)}


NOTHING: dict[str, int] = {**dict.fromkeys(OF_THE_GOAL, 0), "tenants": 0}
EVERYTHING: dict[str, int] = {**dict.fromkeys(OF_THE_GOAL, 1), "tenants": 1}


def state(stack: Stack, name: str) -> Run:
    """A goal with one run of a task in the named state, and with a plan and a tool call."""
    goal = new_goal(stack, seed_tenant(stack.engines["owner"]))
    run = Run(goal.tenant, goal.goal, **TASK)
    age = {"expired": 450, "expired, call open": 451, "nearly expired": 440}.get(name, 160)
    add_run(stack, run, age=age)
    add_texts(stack, run)
    call: dict[str, dict[str, Any]] = {
        "call open": {"age": 100},
        "expired, call open": {"age": 140},
        "finished": {"age": 100, "finished": True},
        "lost": {"age": 150},
        "closed by a settlement": {"age": 1, "by": "settlement"},
    }
    if name in call:
        add_call(stack, run, **call[name])
    return run


@pytest.mark.parametrize("name", ["finished", "lost", "closed by a settlement", "expired", "expired, call open"])
def test_the_text_of_a_goal_without_an_open_run_is_invisible(head: Stack, name: str) -> None:
    run = state(head, name)
    assert seen(head, run, run.tenant) == NOTHING


def test_a_settled_run_is_invisible_whatever_its_call_says(head: Stack) -> None:
    """A settlement needs a row in model_calls: a call still open must be finished or lost before, or be the settlement's."""
    run = state(head, "no call")
    assert seen(head, run, run.tenant) == EVERYTHING
    assert settle(head, run, "not_started", 0) == Refused("23503", "settlement_has_a_call", False)
    settlement = {**run.key, "by": "settlement"}
    sql = "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, :p, :n, :by)"
    assert run_sql(head.engines["app"], sql, settlement, run.tenant, commit=True) == 1
    assert settle(head, run, "not_started", 0) == 1
    assert seen(head, run, run.tenant) == NOTHING
    assert run_sql(head.engines["agent"], CLAIM, run.key, run.tenant) == POLICY  # and it can never be claimed


@pytest.mark.parametrize("name", ["no call", "call open", "nearly expired"])
def test_the_agent_sees_a_goal_only_while_its_run_is_open_and_only_with_its_tenant(head: Stack, name: str) -> None:
    run = state(head, name)
    other_goal = new_goal(head, run.tenant)  # the same tenant, no run
    other = state(head, "no call")
    assert seen(head, run, run.tenant) == EVERYTHING
    assert seen(head, run, None) == NOTHING and seen(head, run, other.tenant) == NOTHING
    assert seen(head, other_goal, run.tenant) == NOTHING | {"tenants": 1}
    assert run_sql(head.engines["agent"], "SELECT id FROM goals", tenant=run.tenant) == 1
    assert run_sql(head.engines["agent"], "SELECT id FROM goals") == 0


def test_an_old_run_does_not_hide_a_new_one(head: Stack) -> None:
    """The next task of the goal reads the results of the ones before, while it is open itself."""
    first = state(head, "finished")
    second = add_run(head, first._replace(phase="task:2:1"))
    assert seen(head, second, second.tenant) == EVERYTHING
    add_call(head, second, finished=True)
    assert seen(head, second, second.tenant) == NOTHING


def test_the_agent_sees_a_call_for_450_seconds(head: Stack) -> None:
    goal = new_goal(head, seed_tenant(head.engines["owner"]))
    for no, age in ((1, 440), (2, 451)):
        add_call(head, add_run(head, goal._replace(no=no), age=age), age=age, finished=True)
    sql = "SELECT claimed_by, started_at, finished_at FROM model_calls WHERE goal_id = :g"
    assert run_sql(head.engines["agent"], sql, {"g": goal.goal}, goal.tenant) == 1
    assert run_sql(head.engines["agent"], sql, {"g": goal.goal}) == 0


def seconds(source: str) -> list[int]:
    return [int(h) * 3600 + int(m) * 60 + int(s) for h, m, s in re.findall(r"'(\d\d):(\d\d):(\d\d)'::interval", source)]


def test_the_read_window_of_calls_covers_the_end_time_of_a_run(head: Stack) -> None:
    """SR-142 (b): the policy on agent_runs finds "finished" in model_calls, through the agent's own window. If a run could
    live longer than the window, a finished call would leave it, and the closed goal would be readable again."""
    owner, agent = head.engines["owner"], head.engines["agent"]
    with owner.connect() as c:
        policies = {
            r.policyname: r.qual or r.with_check
            for r in c.execute(text("SELECT policyname, qual, with_check FROM pg_policies WHERE policyname LIKE '%agent%'"))
        }
        longest = c.execute(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'agent_runs_end_time'")).scalar_one()
        default = c.execute(
            text(
                "SELECT pg_get_expr(adbin, adrelid) FROM pg_attrdef d JOIN pg_attribute a ON a.attrelid = d.adrelid AND"
                " a.attnum = d.adnum WHERE a.attrelid = 'agent_runs'::regclass AND a.attname = 'expires_at'"
            )
        ).scalar_one()
    window = seconds(policies["model_calls_agent_recent"])
    assert window == seconds(longest) == seconds(default) == [RUN_SECONDS] == [450]
    for name in ("agent_runs_agent_open", "model_calls_agent_claim", "model_calls_agent_once"):
        assert seconds(policies[name]) == [MODEL_CALL_LIMIT_SECONDS] == [150], name

    # And as it works: a run that lives as long as it can, whose call was made and finished at once.
    goal = new_goal(head, seed_tenant(owner))
    add_call(head, add_run(head, goal, age=300), age=300, finished=True)
    asked = "SELECT original_intent FROM goals WHERE id = :g"
    assert run_sql(agent, asked, {"g": goal.goal}, goal.tenant) == 0
    # The proof that the relation of the two numbers matters: with a shorter window the closed goal is open again.
    change = "ALTER POLICY model_calls_agent_recent ON model_calls USING (started_at > clock_timestamp() - interval '{} seconds')"
    with owner.begin() as c:
        c.execute(text(change.format(200)))
    try:
        assert run_sql(agent, asked, {"g": goal.goal}, goal.tenant) == 1
    finally:
        with owner.begin() as c:
            c.execute(text(change.format(450)))
            assert catalog_differences(c, purge_granted=True) == []


def test_no_run_lives_longer_than_450_seconds(head: Stack) -> None:
    """Not even one that the owner of the tables writes, and the default keeps the rule each time."""
    owner, app = head.engines["owner"], head.engines["app"]
    goal = new_goal(head, seed_tenant(owner))
    row = run_row(goal)
    for given in ("451 seconds", "0 seconds", "-1 seconds"):
        sql = insert("agent_runs", row).replace(") VALUES (", ", created_at, expires_at) VALUES (")[:-1]
        got = run_sql(owner, f"{sql}, now(), now() + interval '{given}')", row, goal.tenant)
        assert got == Refused("23514", "agent_runs_end_time", False), given
    for no in range(1, 21):
        assert run_sql(app, insert("agent_runs", row), row | {"run_no": no}, goal.tenant, commit=True) == 1
    with tenant_transaction(app, goal.tenant) as c:
        lives = c.execute(text("SELECT extract(epoch FROM expires_at - created_at) FROM agent_runs")).scalars().all()
    assert len(lives) == 20 and all(449.9 < s <= 450 for s in lives)


# ---- the claim: once, in time, and only for a run that is there -------------------------------------------------


def test_claims_that_are_refused(head: Stack) -> None:
    owner, agent = head.engines["owner"], head.engines["agent"]
    goal, other = new_goal(head, seed_tenant(owner)), new_goal(head, seed_tenant(owner))
    add_run(head, other)

    def claim(run: Run, tenant: uuid.UUID | None = goal.tenant) -> int | Refused:
        return run_sql(agent, CLAIM, run.key, tenant)

    assert claim(goal) == POLICY  # no run
    add_run(head, goal)
    assert claim(goal._replace(no=2)) == POLICY and claim(goal._replace(phase="task:1:1")) == POLICY
    assert claim(goal, None) == POLICY and claim(goal, other.tenant) == POLICY  # no tenant, or another one
    assert claim(other) == POLICY and claim(other._replace(tenant=goal.tenant)) == POLICY
    for age in (301, 449, 451):  # less than one call limit is left
        assert claim(add_run(head, goal._replace(no=age), age=age)) == POLICY, age
    assert claim(add_run(head, goal._replace(no=3), age=298)) == 1  # the proof that the time is the reason
    # What the row says is limited as well.
    assert run_sql(agent, CLAIM.replace("'agent'", "'settlement'"), goal.key, goal.tenant) == POLICY
    assert run_sql(agent, CLAIM.replace("'agent'", "'relay'"), goal.key, goal.tenant) == POLICY
    timed = CLAIM.replace("claimed_by)", "claimed_by, started_at)")[:-1] + ", clock_timestamp() + interval '1 hour')"
    assert run_sql(agent, timed, goal.key, goal.tenant) == DENIED
    finished = CLAIM.replace("claimed_by)", "claimed_by, finished_at, outcome)")[:-1] + ", clock_timestamp(), 'stopped')"
    assert run_sql(agent, finished, goal.key, goal.tenant) == DENIED
    assert claim(goal) == 1


def test_a_run_is_claimed_once(head: Stack) -> None:
    agent = head.engines["agent"]
    run = add_run(head, new_goal(head, seed_tenant(head.engines["owner"])))
    once = CLAIM + " ON CONFLICT DO NOTHING RETURNING started_at"
    assert run_sql(agent, once, run.key, run.tenant, commit=True) == 1
    assert run_sql(agent, once, run.key, run.tenant) == 0  # the repeated attempt learns that it was not the first
    assert run_sql(agent, CLAIM, run.key, run.tenant) == Refused("23505", "model_calls_pkey", False)
    # finished: no longer an open run, so now the policy answers first
    finish = f"UPDATE model_calls SET finished_at = clock_timestamp(), outcome = 'stopped' WHERE {SAME_RUN}"
    assert run_sql(agent, finish, run.key, run.tenant, commit=True) == 1
    assert run_sql(agent, once, run.key, run.tenant) == POLICY


@pytest.mark.parametrize("first", ["agent", "settlement"])
def test_a_claim_and_a_settlement_at_the_same_moment(head: Stack, first: str) -> None:
    """The primary key decides: the second one waits for the first and then finds the row."""
    run = add_run(head, new_goal(head, seed_tenant(head.engines["owner"])))
    of = {
        name: CLAIM.replace("'agent'", f"'{name}'") + " ON CONFLICT DO NOTHING" for name in ("agent", "settlement")
    }
    engine = {"agent": head.engines["agent"], "settlement": head.engines["app"]}
    second = "settlement" if first == "agent" else "agent"
    got: list[int | Refused] = []
    with tenant_transaction(engine[first], run.tenant) as c:
        assert c.execute(text(of[first]), run.key).rowcount == 1
        t = threading.Thread(target=lambda: got.append(run_sql(engine[second], of[second], run.key, run.tenant)))
        t.start()
        t.join(0.7)
        assert t.is_alive() and got == []
    t.join(10)
    assert got == [0]
    with tenant_transaction(head.engines["app"], run.tenant) as c:
        assert c.execute(text("SELECT claimed_by FROM model_calls WHERE goal_id = :g"), {"g": run.goal}).scalars().all() == [first]


# ---- the end of a call: once, in time, and never with a time that has not come (SR-142 a) ------------------------

NOW = "clock_timestamp()"


def finishing(finished_at: str = NOW, outcome: str = "'valid'", answer: str = "'{}'", more: str = "") -> str:
    return f"UPDATE model_calls SET finished_at = {finished_at}, outcome = {outcome}, answer = {answer}{more} WHERE {SAME_RUN}"


def test_updates_of_a_call_that_are_refused(head: Stack) -> None:
    owner, agent = head.engines["owner"], head.engines["agent"]
    goal = new_goal(head, seed_tenant(owner))
    run = add_call(head, add_run(head, goal, age=100), age=50)

    def finish(sql: str, target: Run = run, tenant: uuid.UUID | None = goal.tenant) -> int | Refused:
        return run_sql(agent, sql, target.key, tenant)

    for sql in (
        finishing("NULL"),
        finishing("NULL", "NULL", "NULL"),
        finishing(NOW, "NULL", "NULL"),
        finishing(f"{NOW} + interval '1 second'"),
        finishing(f"{NOW} + interval '1 hour'"),
        finishing("'infinity'"),
        finishing("started_at - interval '1 microsecond'"),
        finishing("'-infinity'"),
    ):
        assert finish(sql) == POLICY, sql
    for more in ("claimed_by = 'settlement'", f"started_at = {NOW}", "run_no = 2", "tenant_id = tenant_id"):
        assert finish(finishing(more=f", {more}")) == DENIED, more
    assert finish(finishing(), run, None) == 0 and finish(finishing(), run, uuid.uuid4()) == 0
    # Too late: the settlement may have counted the call as unknown already.
    late = add_call(head, add_run(head, goal._replace(no=2), age=200), age=150)
    assert finish(finishing(), late) == 0
    in_time = add_call(head, add_run(head, goal._replace(no=3), age=200), age=145)
    assert finish(finishing(), in_time) == 1
    # The claim of a settlement is not the agent's.
    theirs = add_call(head, add_run(head, goal._replace(no=4)), by="settlement")
    assert finish(finishing(), theirs) == 0
    # Not without the row, and a claim is not a result.
    assert finish(finishing(), add_run(head, goal._replace(no=5))) == 0
    assert finish(finishing()) == 1


def test_a_call_ends_once(head: Stack) -> None:
    agent = head.engines["agent"]
    goal = new_goal(head, seed_tenant(head.engines["owner"]))
    run = add_call(head, add_run(head, goal), age=0)
    assert run_sql(agent, finishing(more=", tokens_in = 100, tokens_out = 20"), run.key, run.tenant, commit=True) == 1
    for sql in (finishing(more=", tokens_in = 0"), finishing(outcome="'stopped'", answer="NULL"), finishing("NULL", "NULL", "NULL")):
        assert run_sql(agent, sql, run.key, run.tenant) == 0
    assert run_sql(agent, finishing().replace(f" WHERE {SAME_RUN}", ""), tenant=run.tenant) == 0
    # Its own text can no longer be read, by any way: the column was never readable.
    assert run_sql(agent, "SELECT answer FROM model_calls", tenant=run.tenant) == DENIED
    assert run_sql(agent, finishing() + " RETURNING answer", run.key, run.tenant) == DENIED
    assert run_sql(agent, "SELECT outcome, tokens_in FROM model_calls", tenant=run.tenant) == DENIED
    with tenant_transaction(head.engines["app"], run.tenant) as c:
        assert c.execute(text(f"SELECT outcome, tokens_in, tokens_out FROM model_calls WHERE {SAME_RUN}"), run.key).one() == ("valid", 100, 20)
    # The app role reads it and cannot change it either.
    for sql in (finishing(), f"DELETE FROM model_calls WHERE {SAME_RUN}", "UPDATE agent_runs SET run_no = 9"):
        assert run_sql(head.engines["app"], sql, run.key if ":t" in sql else {}, run.tenant) == DENIED


# ---- what a row can say ------------------------------------------------------------------------------------


def wrong(engine: Engine, table: str, row: dict[str, Any], tenant: uuid.UUID) -> str | None:
    got = run_sql(engine, insert(table, row), row, tenant)
    assert got == 1 or isinstance(got, Refused) and got.state in {"23514", "23503"}, got
    return None if got == 1 else got.constraint  # type: ignore[union-attr]


def test_values_of_a_run(head: Stack) -> None:
    app, tenant = head.engines["app"], seed_tenant(head.engines["owner"])
    goal, other = new_goal(head, tenant), new_goal(head, seed_tenant(head.engines["owner"]))
    task = goal._replace(phase="task:12:3", no=999)
    cases: list[tuple[Run, dict[str, Any], str | None]] = [
        (goal, {}, None),
        (task, {"agent": "qualification", "rights": ["goal.read", "evidence.read"]}, None),
        (goal, {"rights": []}, None),
        (goal, {"estimate_minor": 2**53 - 1}, None),
        (goal, {"estimate_minor": 0}, "agent_runs_estimate_range"),
        (goal, {"estimate_minor": -1}, "agent_runs_estimate_range"),
        (goal, {"estimate_minor": 2**53}, "agent_runs_estimate_range"),
        (goal, {"rights": ["goal.read", "budget.change"]}, "agent_runs_rights_values"),
        (goal, {"rights": ["goal.read", "goal.read", "goal.read"]}, "agent_runs_rights_values"),
        (goal, {"agent": "research"}, "agent_runs_director_plans"),
        (task, {"agent": "revenue_director"}, "agent_runs_director_plans"),
        (task, {"agent": "sales"}, "agent_runs_agent_values"),
        (goal, {"day_start": "2026-10-01T00:00:00Z"}, "agent_runs_windows"),
        (goal, {"release_hash": "0A" * 32}, "agent_runs_release_hash_check"),
        (goal, {"model_id": "Mock 1"}, "agent_runs_model_id_check"),
        (goal, {"agent_version": ""}, "agent_runs_agent_version_check"),
        (goal, {"prompt_revision": "a" * 129}, "agent_runs_prompt_revision_check"),
        (goal._replace(goal=other.goal), {}, "agent_runs_goal_fk"),
        *((goal._replace(no=no), {}, "agent_runs_run_no_range") for no in (0, -1, 1000)),
        *(
            (goal._replace(phase=phase), {"agent": "research"}, "agent_runs_phase_form")
            for phase in ("task:0:1", "task:13:1", "task:1:0", "task:1:4", "task:1", "task:01:1", "plan ", "PLAN", "", "plan\n")
        ),
    ]
    for run, overrides, constraint in cases:
        assert wrong(app, "agent_runs", run_row(run, **overrides), tenant) == constraint, (run, overrides)
    assert run_sql(app, insert("agent_runs", run_row(goal)), run_row(other), tenant) == POLICY  # another tenant's row


VALID = {"outcome": "valid", "answer": '{"tasks": []}', "tokens_in": 1, "tokens_out": 0}
REFUSALS = (
    "too_large too_deep not_json duplicate_key number_form schema task_numbers dependency_order plan_too_deep tool_not_allowed"
    " budget_exceeds_goal deadline_too_short context_too_large model_error model_timeout"
).split()


def test_values_of_a_result(head: Stack) -> None:
    agent = head.engines["agent"]
    goal = new_goal(head, seed_tenant(head.engines["owner"]))
    run = add_call(head, add_run(head, goal))

    def stored(**values: Any) -> str | None:
        sets = ", ".join(f"{c} = CAST(:{c} AS jsonb)" if c == "answer" else f"{c} = :{c}" for c in values)
        got = run_sql(agent, f"UPDATE model_calls SET finished_at = {NOW}, {sets} WHERE {SAME_RUN}", values | run.key, run.tenant)
        assert got == 1 or isinstance(got, Refused) and got.state == "23514", got
        return None if got == 1 else got.constraint  # type: ignore[union-attr]

    assert stored(**VALID) is None and stored(outcome="valid", answer="{}") is None  # without counts: unknown cost
    assert stored(outcome="stopped") is None and stored(outcome="stopped", tokens_in=5) is None
    for code in REFUSALS:
        assert stored(outcome="invalid", refusal_code=code, tokens_in=9, tokens_out=9) is None, code
        assert stored(outcome="stopped", refusal_code=code) == "model_calls_refusal_code_if_invalid"
        assert stored(outcome="valid", refusal_code=code, answer="{}") == "model_calls_refusal_code_if_invalid"
    assert stored(outcome="invalid", refusal_code="other") == "model_calls_refusal_code_values"
    assert stored(outcome="invalid") == "model_calls_refusal_code_if_invalid"
    assert stored(outcome="invalid", refusal_code="schema", answer='{"a": 1}') == "model_calls_answer_only_if_valid"
    assert stored(outcome="stopped", answer='{"a": 1}') == "model_calls_answer_only_if_valid"
    assert stored(outcome="valid") == "model_calls_answer_only_if_valid"
    for outcome in ("failed", "overrun", "unknown", "VALID", ""):
        assert stored(outcome=outcome) == "model_calls_outcome_values", outcome
    for count in (-1, 2**53):
        assert stored(**(VALID | {"tokens_in": count})) == "model_calls_tokens_in_range"
        assert stored(**(VALID | {"tokens_out": count})) == "model_calls_tokens_out_range"
    for answer in ("[]", "null", '"text"', "1"):
        assert stored(**(VALID | {"answer": answer})) == "model_calls_answer_size", answer
    # The largest answer that the program accepts (16 KiB as read) fits, although jsonb adds a space after each comma.
    largest = '{"a":[1' + ",1" * ((16384 - 9) // 2) + "]}"
    assert len(largest) in (16383, 16384) and stored(**(VALID | {"answer": largest})) is None
    assert stored(**(VALID | {"answer": '{"a": "' + "x" * 24576 + '"}'})) == "model_calls_answer_size"
    # A claim of a settlement can hold no result, whoever writes it.
    theirs = add_call(head, add_run(head, goal._replace(no=2)), by="settlement")
    sql = f"UPDATE model_calls SET finished_at = {NOW}, outcome = 'stopped' WHERE {SAME_RUN}"
    assert run_sql(head.engines["owner"], sql, theirs.key, theirs.tenant) == Refused("23514", "model_calls_settlement_is_empty", False)
    sql = f"UPDATE model_calls SET tokens_in = 1 WHERE {SAME_RUN}"
    assert run_sql(head.engines["owner"], sql, run.key, run.tenant) == Refused("23514", "model_calls_open_is_empty", False)


def test_a_settlement_can_neither_hide_nor_invent_an_overrun(head: Stack) -> None:
    app = head.engines["app"]
    goal = new_goal(head, seed_tenant(head.engines["owner"]))
    run = add_call(head, add_run(head, goal), finished=True)  # reserved: 410

    def said(outcome: str, charged: int, reserved: int = 410, target: Run = run) -> str | None:
        got = run_sql(app, SETTLE, target.key | {"outcome": outcome, "charged": charged, "reserved": reserved}, run.tenant)
        assert got == 1 or isinstance(got, Refused) and got.state in {"23514", "23503"}, got
        return None if got == 1 else got.constraint  # type: ignore[union-attr]

    assert said("measured", 0) is None and said("measured", 410) is None and said("overrun", 411) is None
    assert said("not_started", 0) is None and said("stopped", 410) is None and said("unknown", 410) is None
    assert said("measured", 411) == "overrun_is_told" and said("overrun", 410) == "overrun_is_told"
    assert said("unknown", 411) == said("stopped", 411) == "overrun_is_told"
    # What is reserved is what the run says, not what the settlement says.
    for reserved in (409, 411, 100_000):
        assert said("measured", 7, reserved) == "settlement_of_its_reservation", reserved
    assert said("overrun", 411, 100) == "settlement_of_its_reservation"
    # The three outcomes with a fixed charge (section 5.4)
    assert said("not_started", 1) == said("stopped", 0) == said("stopped", 409) == "usage_settlements_charge_rule"
    assert said("unknown", 0) == said("unknown", 409) == "usage_settlements_charge_rule"
    assert said("measured", -1) == "usage_settlements_charged_range" == said("overrun", 2**53)
    assert said("released", 0) == "usage_settlements_outcome_values"
    # No settlement without the row in model_calls, and one per run
    unclaimed = add_run(head, goal._replace(no=2))
    assert said("not_started", 0, target=unclaimed) == "settlement_has_a_call"
    assert settle(head, run) == 1 and settle(head, run) == Refused("23505", "usage_settlements_pkey", False)
    for sql in ("UPDATE usage_settlements SET charged_minor = 0", "DELETE FROM usage_settlements"):
        assert run_sql(app, sql, tenant=run.tenant) == DENIED


def test_values_of_plans_tool_calls_and_decisions(head: Stack) -> None:
    app = head.engines["app"]
    goal = new_goal(head, seed_tenant(head.engines["owner"]))
    task = add_run(head, goal._replace(phase="task:1:1"))
    add_run(head, goal)
    key = dict(zip(KEY, task, strict=True))
    plan = {"tenant_id": goal.tenant, "goal_id": goal.goal, "plan_no": 1, "plan": "{}"}
    for overrides, constraint in (
        ({}, None), ({"plan_no": 999}, None), ({"plan_no": 0}, "goal_plans_plan_no_range"),
        ({"plan_no": 1000}, "goal_plans_plan_no_range"), ({"plan": "[]"}, "goal_plans_plan_size"),
        ({"plan": '{"a": "' + "x" * 24576 + '"}'}, "goal_plans_plan_size"), ({"goal_id": uuid.uuid4()}, "goal_plans_goal_fk"),
    ):  # fmt: skip
        assert wrong(app, "goal_plans", plan | overrides, goal.tenant) == constraint, overrides
    tool = key | {"tool": "read_goal_summary", "arguments": "{}", "result": "{}"}
    largest = '{"a":[1' + ",1" * ((4096 - 9) // 2) + "]}"
    for overrides, constraint in (
        ({}, None), ({"tool": "read_synthetic_accounts", "result": largest}, None),
        ({"tool": "send_message"}, "tool_calls_tool_values"), ({"arguments": "[]"}, "tool_calls_arguments_size"),
        ({"result": "null"}, "tool_calls_result_size"), ({"result": '{"a": "' + "x" * 6144 + '"}'}, "tool_calls_result_size"),
        ({"phase": "plan"}, "tool_calls_not_for_a_plan"), ({"run_no": 2}, "tool_calls_run_fk"),
    ):  # fmt: skip
        assert wrong(app, "tool_calls", tool | overrides, goal.tenant) == constraint, overrides
    allow = key | decision_columns()
    deny = allow | {"decision": "deny", "reason": "unknown_tool", "tool": None, "tier": None, "arguments_hash": None}
    for row, constraint in (
        (allow, None), (allow | {"decision_phase": "pre_dispatch"}, None), (deny, None), (deny | {"tier": "R4"}, None),
        (allow | {"tier": "R1"}, "policy_decisions_allow_is_r0"), (allow | {"tier": None}, "policy_decisions_allow_is_r0"),
        (allow | {"tool": None}, "policy_decisions_allow_is_r0"),
        (allow | {"arguments_hash": None}, "policy_decisions_allow_is_r0"),
        (allow | {"reason": "not_permitted"}, "policy_decisions_deny_has_reason"),
        (deny | {"reason": None}, "policy_decisions_deny_has_reason"),
        (deny | {"reason": "because"}, "policy_decisions_reason_values"),
        (allow | {"decision": "maybe"}, "policy_decisions_decision_values"),
        (allow | {"decision_phase": "later"}, "policy_decisions_decision_phase_values"),
        (allow | {"tool": "send_message"}, "policy_decisions_tool_values"),
        (deny | {"tier": "R5"}, "policy_decisions_tier_values"),
        (allow | {"actor_type": "human"}, "policy_decisions_actor_type_values"),
        (allow | {"actor_id": "with space"}, "policy_decisions_actor_id_check"),
        (allow | {"on_behalf_of": ""}, "policy_decisions_on_behalf_of_check"),
        (allow | {"arguments_hash": "x"}, "policy_decisions_arguments_hash_check"),
        (allow | {"run_no": 2}, "policy_decisions_run_fk"),
    ):  # fmt: skip
        assert wrong(app, "policy_decisions", row, goal.tenant) == constraint, row


def test_the_new_operation_keys(head: Stack) -> None:
    app, goal = head.engines["app"], new_goal(head, seed_tenant(head.engines["owner"]))
    sql = "INSERT INTO goal_operations (tenant_id, goal_id, operation_key) VALUES (:t, :g, :k)"

    def key(k: str) -> int | Refused:
        return run_sql(app, sql, {"t": goal.tenant, "g": goal.goal, "k": k}, goal.tenant)

    for good in ("planning:1", "step:3", "failed:9", "plan_accepted:2", "blocked:999999999", "budget_paused:1", "budget_expired:7",
                 "used:plan:1", "used:plan:999", "used:task:12:3:1", "used:task:1:1:42"):  # fmt: skip
        assert key(good) == 1, good
    for bad in ("used:plan", "used:plan:0", "used:plan:1000", "used:task:13:1:1", "used:task:1:4:1", "used:task:1:1", "plan_accepted:0",
                "blocked:", "budget_paused:1234567890", "resumed:1", "step:4", "used:plan:1\n", " used:plan:1"):  # fmt: skip
        assert key(bad) == Refused("23514", "goal_operations_key_form", False), repr(bad)


# ---- the two counters (sections 5.1 and 6) ---------------------------------------------------------------------


ADD_DAY = "INSERT INTO spend_days (tenant_id, window_start) VALUES (:t, :w) ON CONFLICT (tenant_id, window_start) DO NOTHING"
ADD_MONTH = "INSERT INTO spend_months (window_start) VALUES (:w) ON CONFLICT (window_start) DO NOTHING"


def test_the_counters(head: Stack) -> None:
    app, owner = head.engines["app"], head.engines["owner"]
    a, b = seed_tenant(owner), seed_tenant(owner)
    day, month = "2026-12-26T18:30:00Z", "2026-01-31T18:30:00Z"
    use = "UPDATE spend_{} SET used_minor = used_minor + :m WHERE window_start = :w"
    assert run_sql(app, ADD_DAY, {"t": a, "w": day}, a, commit=True) == 1 and run_sql(app, ADD_DAY, {"t": a, "w": day}, a) == 0
    assert run_sql(app, ADD_DAY, {"t": b, "w": day}, a) == POLICY and run_sql(app, ADD_DAY, {"t": a, "w": day}) == POLICY
    assert run_sql(app, use.format("days"), {"m": 410, "w": day}, a, commit=True) == 1
    assert run_sql(app, use.format("days"), {"m": 410, "w": day}, b) == 0  # another tenant's day
    # The month belongs to no tenant: each one adds to the same number, and learns only that number.
    assert run_sql(app, ADD_MONTH, {"w": month}, a, commit=True) == 1 and run_sql(app, ADD_MONTH, {"w": month}, b) == 0
    for tenant in (a, b):
        assert run_sql(app, use.format("months"), {"m": 5, "w": month}, tenant, commit=True) == 1
    with app.connect() as c:
        assert c.execute(text("SELECT used_minor FROM spend_months WHERE window_start = :w"), {"w": month}).scalar_one() == 10
    for table, tenant in (("days", a), ("months", a)):
        w = day if table == "days" else month
        for amount in (-411, 2**53):
            assert run_sql(app, use.format(table), {"m": amount, "w": w}, tenant) == Refused("23514", f"spend_{table}_used_range", False)
        for sql in (f"UPDATE spend_{table} SET window_start = now()", f"DELETE FROM spend_{table}", f"TRUNCATE spend_{table}"):
            assert run_sql(app, sql, tenant=tenant) == DENIED, sql
        assert run_sql(app, f"SELECT used_minor FROM spend_{table} FOR UPDATE", tenant=tenant) >= 1  # type: ignore[operator]
    preset = "INSERT INTO spend_months (window_start, used_minor) VALUES (now(), 0)"
    assert run_sql(app, preset, tenant=a) == DENIED


# -- one row per calendar window, whatever the zone (Q-87)

DAYS, MONTHS = 731, 24  # two years; the leap year 2028 is in the test of all zones
DAY_KEY = "date_trunc('day', ((d AT TIME ZONE z.name) AT TIME ZONE 'UTC') + interval '13 hours 45 minutes')"
MONTH_KEY = "date_trunc('month', ((d AT TIME ZONE z.name) AT TIME ZONE 'UTC') + interval '15 days')"


def window(kind: SpendWindow, at: datetime) -> datetime:
    """The start of the day or month that contains ``at``, in the zone of ``at``, as the program calculates it."""
    assert isinstance(at.tzinfo, ZoneInfo)
    return window_start_utc(at.astimezone(UTC), at.tzinfo.key, kind)


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "Europe/Berlin", "America/New_York", "Pacific/Auckland", "Pacific/Chatham", "UTC"])
def test_the_real_windows_of_a_zone_are_all_accepted(blank: Stack, zone: str) -> None:
    """Every day and month of two years, in one transaction as the app role."""
    noon, tenant = datetime(2026, 1, 1, 12, tzinfo=ZoneInfo(zone)), seed_tenant(blank.engines["owner"])
    days = {window(SpendWindow.DAY, noon + timedelta(days=n)) for n in range(DAYS)}
    months = {window(SpendWindow.MONTH, noon + timedelta(days=n)) for n in range(DAYS - 1)}
    assert len(days) == DAYS and len(months) == MONTHS
    with tenant_transaction(blank.engines["app"], tenant) as c:
        for w in sorted(days):
            assert c.execute(text(ADD_DAY), {"t": tenant, "w": w}).rowcount == 1, w
        for w in sorted(months):
            assert c.execute(text(ADD_MONTH), {"w": w}).rowcount == 1, w


DAY_TAKEN, MONTH_TAKEN = (Refused("23505", f"spend_{w}_one_zone", False) for w in ("days", "months"))


def test_a_second_zone_for_the_same_window_is_refused(blank: Stack) -> None:
    app, owner = blank.engines["app"], blank.engines["owner"]
    a, b = seed_tenant(owner), seed_tenant(owner)
    kolkata = datetime(2026, 12, 1, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert run_sql(app, ADD_DAY, {"t": a, "w": kolkata}, a, commit=True) == 1
    assert run_sql(app, ADD_MONTH, {"w": kolkata}, a, commit=True) == 1
    for zone in ("UTC", "Europe/Berlin", "America/New_York", "Pacific/Auckland", "Pacific/Honolulu", "Asia/Tokyo"):
        other = datetime(2026, 12, 1, tzinfo=ZoneInfo(zone))
        assert run_sql(app, ADD_DAY, {"t": a, "w": other}, a) == DAY_TAKEN, zone
        assert run_sql(app, ADD_MONTH, {"w": other}, b) == MONTH_TAKEN, zone  # the month belongs to all tenants
        assert run_sql(app, ADD_DAY, {"t": b, "w": other}, b) == 1  # another tenant's day is another counter
        # A deliberate change of the zone waits for the next window, and then it works.
        assert run_sql(app, ADD_DAY, {"t": a, "w": other + timedelta(days=1)}, a) == 1
        assert run_sql(app, ADD_MONTH, {"w": datetime(2027, 1, 1, tzinfo=ZoneInfo(zone))}, a) == 1
    # Why the program must name the key: a bare DO NOTHING hides the conflict, and there is no row to add to.
    utc = {"t": a, "w": datetime(2026, 12, 1, tzinfo=ZoneInfo("UTC"))}
    assert run_sql(app, ADD_DAY.replace("(tenant_id, window_start) DO", "DO"), utc, a) == 0
    assert run_sql(app, "UPDATE spend_days SET used_minor = 1 WHERE tenant_id = :t AND window_start = :w", utc, a) == 0


ONE_ZONE = {"spend_days_one_zone", "spend_months_one_zone"}


def book(stack: Stack, tenant: uuid.UUID, at: datetime) -> str | None:
    """Both rows in one transaction, as a reservation does. Returns the index that refused, if one did."""
    try:
        with tenant_transaction(stack.engines["app"], tenant) as c:
            c.execute(text(ADD_DAY), {"t": tenant, "w": window(SpendWindow.DAY, at)})
            c.execute(text(ADD_MONTH), {"w": window(SpendWindow.MONTH, at)})
    except exc.IntegrityError as e:
        return str(e.orig.diag.constraint_name)  # type: ignore[union-attr]
    return None


def day_rows(stack: Stack, tenant: uuid.UUID) -> int | Refused:
    return run_sql(stack.engines["app"], "SELECT 1 FROM spend_days", tenant=tenant)


@pytest.mark.parametrize("far", ["Pacific/Kiritimati", "Pacific/Pago_Pago", "Etc/GMT+12"])
@pytest.mark.parametrize("far_first", [False, True])
def test_the_month_refuses_the_zones_that_the_day_index_misses(blank: Stack, far: str, far_first: bool) -> None:
    tenant = seed_tenant(blank.engines["owner"])
    first, second = (ZoneInfo(z) for z in ((far, "Asia/Kolkata") if far_first else ("Asia/Kolkata", far)))
    today = datetime(2026, 12, 15, 12, tzinfo=first)
    assert book(blank, tenant, today) is None and day_rows(blank, tenant) == 1
    same_date = today.replace(tzinfo=second)
    row = {"t": tenant, "w": window(SpendWindow.DAY, same_date)}
    assert run_sql(blank.engines["app"], ADD_DAY, row, tenant) == 1  # the day alone would be counted twice
    assert book(blank, tenant, same_date) == "spend_months_one_zone"
    assert book(blank, tenant, today.astimezone(second)) in ONE_ZONE  # and at the same moment
    assert day_rows(blank, tenant) == 1  # nothing of the refused reservation is left


@pytest.mark.parametrize("west", ["America/New_York", "UTC", "Pacific/Honolulu"])
def test_around_the_change_of_the_month_two_zones_book_different_months(blank: Stack, west: str) -> None:
    """What remains: for some hours the one zone is in the new month and the other in the old one. They use two rows, but of
    two months and two dates; no window is counted twice. After that the first one to book in a month decides the zone."""
    tenant, kolkata = seed_tenant(blank.engines["owner"]), ZoneInfo("Asia/Kolkata")
    new = datetime(2026, 12, 1, 1, tzinfo=kolkata)
    old = new.astimezone(ZoneInfo(west))
    assert (old.month, old.day) == (11, 30)
    assert book(blank, tenant, old) is None and book(blank, tenant, new) is None
    assert book(blank, tenant, old) is None and book(blank, tenant, new) is None  # both go on
    assert book(blank, tenant, new - timedelta(days=1)) in ONE_ZONE  # the old month twice: no
    assert book(blank, tenant, old + timedelta(days=1)) in ONE_ZONE  # nor the new one
    assert day_rows(blank, tenant) == 2


def test_around_the_change_of_the_month_a_far_zone_is_refused_at_once(blank: Stack) -> None:
    """The day key of a zone outside the range is that of the neighbouring date, so here even the two dates conflict."""
    tenant = seed_tenant(blank.engines["owner"])
    new = datetime(2026, 12, 1, 1, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert book(blank, tenant, new.astimezone(ZoneInfo("Pacific/Pago_Pago"))) is None
    assert book(blank, tenant, new) == "spend_days_one_zone"


def test_which_zones_the_day_index_does_not_compare(head: Stack) -> None:
    """Every zone that this PostgreSQL knows, each day of 2026 to 2028. No zone may have two days with one key, and the
    month key must be right for all of them. The day key is the date itself, except for the zones named here."""
    with head.engines["owner"].connect() as c:
        c.execute(text("SET LOCAL statement_timeout = '120s'"))
        rows = c.execute(
            text(
                f"SELECT z.name, count(*) AS days, count(DISTINCT {DAY_KEY}) AS keys, count(*) FILTER (WHERE {DAY_KEY} <> d) AS shifted,"
                f" count(*) FILTER (WHERE extract(day FROM d) = 1 AND {MONTH_KEY} <> d) AS wrong_months"
                " FROM pg_timezone_names z, generate_series(timestamp '2026-01-01', timestamp '2028-12-31', interval '1 day') d"
                " WHERE z.name NOT LIKE 'posix%' GROUP BY z.name"
            )
        ).all()
    assert len(rows) > 400 and {r.days for r in rows} == {1096}
    assert [r.name for r in rows if r.keys != r.days] == [] and [r.name for r in rows if r.wrong_months] == []
    assert [r.name for r in rows if 0 < r.shifted < r.days] == []  # none crosses the border when its clock changes
    # +14, and -11 and -12. (Etc/GMT names have the opposite sign.)
    assert {r.name for r in rows if r.shifted} == {
        "Pacific/Kiritimati", "Etc/GMT-14", "Pacific/Pago_Pago", "Pacific/Midway", "Pacific/Niue", "Pacific/Samoa", "US/Samoa",
        "Etc/GMT+11", "Etc/GMT+12",
    }  # fmt: skip


def test_nobody_but_the_app_role_sees_the_month(head: Stack) -> None:
    """Row security without a tenant: a right given by mistake shows nothing, and the owner's program sees no row either."""
    app, owner = head.engines["app"], head.engines["owner"]
    run_sql(app, ADD_MONTH, {"w": "2025-01-01T00:00:00Z"}, commit=True)
    asked = "SELECT used_minor FROM spend_months"
    assert run_sql(app, asked) >= 1 and run_sql(owner, asked) == 0  # type: ignore[operator]
    for name in ("relay", "purge", "monitor", "agent"):
        assert run_sql(head.engines[name], asked) == DENIED, name
        with owner.begin() as c:
            c.execute(text(f"GRANT SELECT ON spend_months TO {ROLES[name]}"))
        try:
            assert run_sql(head.engines[name], asked) == 0, name
        finally:
            with owner.begin() as c:
                c.execute(text(f"REVOKE SELECT ON spend_months FROM {ROLES[name]}"))


# ---- effect_lock and requested_roles (sections 9.3 and 7.3) -------------------------------------------------------


def test_effect_lock_gives_a_lock_and_nothing_else(head: Stack) -> None:
    app, owner = head.engines["app"], head.engines["owner"]
    a, b = seed_tenant(owner), seed_tenant(owner)
    assert run_sql(app, "SELECT status FROM tenants FOR SHARE", tenant=a) == 1
    assert run_sql(app, "SELECT status FROM tenants WHERE id = :b FOR SHARE", {"b": b}, a) == 0
    assert run_sql(app, "UPDATE tenants SET effect_lock = true", tenant=a) == Refused("23514", "tenants_effect_lock_unused", False)
    assert run_sql(owner, "UPDATE tenants SET effect_lock = true", tenant=a) == Refused("23514", "tenants_effect_lock_unused", False)
    assert isinstance(run_sql(app, "UPDATE tenants SET effect_lock = NULL", tenant=a), Refused)
    for change in ("status = 'suspended'", "effect_lock = false, status = 'active'", "region = 'x'", "legal_name = 'x'"):
        assert run_sql(app, f"UPDATE tenants SET {change}", tenant=a) == DENIED, change
    with owner.connect() as c:
        triggers = "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal"
        assert c.execute(text(triggers)).scalar() == 0
        definers = "SELECT count(*) FROM pg_proc WHERE prosecdef AND pronamespace = 'public'::regnamespace"
        assert c.execute(text(definers)).scalar() == 0


def test_requested_roles_are_written_once(head: Stack) -> None:
    app, owner = head.engines["app"], head.engines["owner"]
    tenant = seed_tenant(owner)
    goal = goal_row(tenant)
    sql = (
        "INSERT INTO goals (id, tenant_id, goal_type, industry_pack, requested_by, original_intent, goal_spec, max_model_spend_minor,"
        " currency, deadline, policy_version, requested_roles) VALUES (:id, :tenant_id, :goal_type, :industry_pack, :requested_by,"
        " :original_intent, CAST(:goal_spec AS jsonb), :max_model_spend_minor, :currency, :deadline, :policy_version, :roles)"
    )
    bad = Refused("23514", "goals_requested_roles_values", False)
    for roles in (["admin"], ["business_owner", "root"], ["agent"] * 6, ["Business_owner"]):
        assert run_sql(app, sql, goal | {"roles": roles}, tenant) == bad, roles
    # An empty list is stored: check 7 of the policy then refuses, as for a goal without the value.
    for roles in (None, [], ["enterprise_supervisor", "business_owner"]):
        assert run_sql(app, sql, goal | {"roles": roles}, tenant) == 1
    assert run_sql(app, sql, goal | {"roles": ["business_owner"]}, tenant, commit=True) == 1
    for name in ("app", "relay", "purge", "monitor", "agent"):
        got = run_sql(head.engines[name], "UPDATE goals SET requested_roles = ARRAY['platform_sre']", tenant=tenant)
        assert got == DENIED, name


# ---- the monitor's new columns, with rows -----------------------------------------------------------------------


def test_the_monitor_sees_runs_and_settlements_of_every_tenant(blank: Stack) -> None:
    monitor, owner = blank.engines["monitor"], blank.engines["owner"]
    for _ in range(2):
        run = add_call(blank, add_run(blank, new_goal(blank, seed_tenant(owner))), finished=True)
        assert settle(blank, run) == 1
    for table in ("agent_runs", "usage_settlements"):
        for context in (None, uuid.uuid4()):
            assert run_sql(monitor, f"SELECT {', '.join(MONITOR_COLUMNS[table])} FROM {table}", tenant=context) == 2
        for amount in ("estimate_minor", "reserved_minor", "charged_minor", "rights"):
            got = run_sql(monitor, f"SELECT {amount} FROM {table}")
            assert got == DENIED or isinstance(got, Refused) and got.state == "42703", amount
    # The restrictive policies hold when a write right is given by mistake.
    with owner.begin() as c:
        c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON agent_runs, usage_settlements TO {MONITOR_ROLE}"))
    write = "SET default_transaction_read_only = off"
    with monitor.connect() as c:
        c.execute(text(write))
        c.commit()
        for table, column in (("usage_settlements", "charged_minor = 0"), ("agent_runs", "rights = '{}'")):
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(run.tenant)})
            with pytest.raises(exc.ProgrammingError, match="row-level security"):
                c.execute(text(f"UPDATE {table} SET {column}"))
            c.rollback()
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(run.tenant)})
            assert c.execute(text(f"DELETE FROM {table}")).rowcount == 0
            c.rollback()


# ---- the restrictive policies of the agent are the limit, and the check sees each change ----------------------------


def test_the_agents_policies_hold_when_a_right_is_given_by_mistake(head: Stack) -> None:
    owner, agent = head.engines["owner"], head.engines["agent"]
    closed = state(head, "finished")
    with owner.begin() as c:
        c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON goals, tool_calls, goal_plans, agent_runs TO {A}"))
    for sql in ("UPDATE goals SET updated_at = now()", "DELETE FROM tool_calls", "DELETE FROM goal_plans", "SELECT * FROM goals"):
        assert run_sql(agent, sql, tenant=closed.tenant) == 0, sql
    row = run_row(closed, run_no=2, agent="research")
    assert run_sql(agent, insert("agent_runs", row), row, closed.tenant) == 1  # so only the missing right prevents it (D-61)


@pytest.mark.parametrize(
    ("mutation", "named"),
    [
        ("DROP POLICY agent_runs_agent_open ON agent_runs", "agent_runs_agent_open"),
        ("DROP POLICY goals_agent_open ON goals", "goals_agent_open"),
        ("DROP POLICY tenants_agent_open ON tenants", "tenants_agent_open"),
        ("DROP POLICY goal_plans_agent_open ON goal_plans", "goal_plans_agent_open"),
        ("DROP POLICY tool_calls_agent_open ON tool_calls", "tool_calls_agent_open"),
        ("DROP POLICY model_calls_agent_recent ON model_calls", "model_calls_agent_recent"),
        ("DROP POLICY model_calls_agent_claim ON model_calls", "model_calls_agent_claim"),
        ("ALTER POLICY model_calls_agent_once ON model_calls WITH CHECK (finished_at IS NOT NULL)", "model_calls_agent_once"),
        ("ALTER POLICY model_calls_agent_once ON model_calls USING (claimed_by = 'agent')", "model_calls_agent_once"),
        ("CREATE POLICY plans_all ON goal_plans FOR SELECT USING (true)", "plans_all"),
        ("CREATE POLICY month_all ON spend_months FOR SELECT USING (true)", "month_all"),
        ("ALTER POLICY spend_months_app ON spend_months TO PUBLIC", "spend_months_app"),
        ("ALTER TABLE spend_months NO FORCE ROW LEVEL SECURITY", ""),
        ("ALTER TABLE model_calls DISABLE ROW LEVEL SECURITY", ""),
        (f"GRANT SELECT (answer) ON model_calls TO {A}", "answer"),
        (f"GRANT SELECT (requested_roles) ON goals TO {A}", "requested_roles"),
        (f"GRANT SELECT (outcome) ON usage_settlements TO {A}", "usage_settlements"),
        (f"GRANT SELECT (charged_minor) ON usage_settlements TO {MONITOR_ROLE}", "charged_minor"),
        ("GRANT UPDATE ON usage_settlements TO revenueos_app", "usage_settlements"),
        ("GRANT UPDATE (requested_roles) ON goals TO revenueos_app", "requested_roles"),
        ("GRANT UPDATE (status) ON tenants TO revenueos_app", "tenants"),
        ("GRANT INSERT (expires_at) ON agent_runs TO revenueos_app", "expires_at"),
        ("GRANT INSERT (created_at) ON policy_decisions TO revenueos_app", "policy_decisions created_at"),
        ("GRANT INSERT ON goal_plans TO revenueos_app", "goal_plans"),
        ("REVOKE UPDATE (effect_lock) ON tenants FROM revenueos_app", "effect_lock"),
        ("DROP INDEX spend_days_one_zone", "spend_days_one_zone"),
        ("DROP INDEX spend_months_one_zone", "spend_months_one_zone"),
    ],
)
def test_catalog_check_names_each_change(head: Stack, mutation: str, named: str) -> None:
    with head.engines["owner"].connect() as c:
        c.execute(text(mutation))
        changed, problems = catalog_differences(c, purge_granted=True), rls_catalog_problems(c)
        c.rollback()
    if named:
        assert any(named in d for d in changed), changed
    if "ROW LEVEL" in mutation or "POLICY" in mutation:
        assert problems, "the RLS check must see it too"


@pytest.mark.parametrize(
    ("sql", "name", "definition"),
    [
        ("CREATE INDEX extra ON spend_days (window_start)", "extra",
         "CREATE INDEX extra ON public.spend_days USING btree (window_start)"),
        ("CREATE UNIQUE INDEX extra ON spend_months ((1))", "extra",
         "CREATE UNIQUE INDEX extra ON public.spend_months USING btree ((1))"),
        ("ALTER TABLE spend_days ADD CONSTRAINT one_tenant UNIQUE (tenant_id)", "one_tenant",
         "CREATE UNIQUE INDEX one_tenant ON public.spend_days USING btree (tenant_id)"),
    ],
)  # fmt: skip
def test_an_extra_index_on_a_spend_table_is_named(head: Stack, sql: str, name: str, definition: str) -> None:
    """Review 18.2 point 4. The app role's own start sees it; the relay, which has no right there, does not."""
    with head.engines["owner"].connect() as c:
        assert role_differences(c, "revenueos_app") == role_differences(c, "revenueos_relay") == []
        c.execute(text(sql))
        whole, app = catalog_differences(c, purge_granted=True), role_differences(c, "revenueos_app")
        relay = role_differences(c, "revenueos_relay")
        c.rollback()
    assert whole == app == [f"unexpected index: {name} {definition}"]
    assert relay == []


@pytest.mark.parametrize(
    ("table", "key", "found"),
    [
        ("spend_days", "tenant_id", "changed constraint: spend_days_pkey CREATE UNIQUE INDEX spend_days_pkey ON "
         "public.spend_days USING btree (tenant_id) validated=True"),
        ("spend_days", "window_start, tenant_id", "changed constraint: spend_days_pkey CREATE UNIQUE INDEX spend_days_pkey ON "
         "public.spend_days USING btree (window_start, tenant_id) validated=True"),
        ("spend_months", "window_start, used_minor", "changed constraint: spend_months_pkey CREATE UNIQUE INDEX "
         "spend_months_pkey ON public.spend_months USING btree (window_start, used_minor) validated=True"),
        ("spend_days", None, "missing constraint: spend_days_pkey"),
        ("spend_months", None, "missing constraint: spend_months_pkey"),
    ],
)  # fmt: skip
def test_another_primary_key_on_a_spend_table_is_named(head: Stack, table: str, key: str | None, found: str) -> None:
    """Review note N24-1: the ledger books with ON CONFLICT on exactly this key."""
    with head.engines["owner"].connect() as c:
        c.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT {table}_pkey"))
        if key:
            c.execute(text(f"ALTER TABLE {table} ADD PRIMARY KEY ({key})"))
        whole, app = catalog_differences(c, purge_granted=True), role_differences(c, "revenueos_app")
        c.rollback()
    assert whole == app == [found]


# ---- SR-153: who may take an advisory lock ------------------------------------------------------------------------


def call_of(function: str) -> str:
    """``f(integer,integer)`` as a statement that would take the lock."""
    name, _, kinds = function.partition("(")
    return f"SELECT {name}({', '.join('7' for _ in kinds.split(','))})"


def test_only_the_reviewed_roles_may_take_an_advisory_lock(head: Stack) -> None:
    """Tried, not read: all 16 functions with each role. The owner of the database is the migration role."""
    assert len(ADVISORY_LOCKS) == 16 and len(ADVISORY_UNLOCKS) == 5
    names = {"owner": role_catalog.DATABASE_OWNER}
    may = set()
    for name in ("owner", "app", "relay", "purge", "monitor", "agent", "inspector"):
        for function in sorted(ADVISORY_LOCKS):
            said = as_monitor(head.engines[name], call_of(function))
            assert said in ("42501", "rowcount=1"), (name, function, said)
            may |= {(names.get(name, ROLES[name]), function)} if said != "42501" else set()
        assert as_monitor(head.engines[name], "SELECT pg_advisory_unlock_all()") == "rowcount=1"
    assert may == ADVISORY_RIGHTS == {
        ("revenueos_app", "pg_advisory_xact_lock_shared(integer,integer)"),
        ("revenueos_app", "pg_advisory_xact_lock(integer,integer)"),
        ("the owner of the database", "pg_advisory_xact_lock(integer,integer)"),
    }


def test_no_role_of_ours_may_end_other_sessions(head: Stack) -> None:
    sql = "SELECT count(*) FROM pg_auth_members WHERE roleid = 'pg_signal_backend'::regrole"
    assert head.as_operator(sql).strip() == "0"


@pytest.mark.parametrize("database", ["revenueos", "revenueos_test"])
def test_postgresql_has_exactly_the_reviewed_advisory_functions(head: Stack, database: str) -> None:
    sql = "SELECT p.oid::regprocedure FROM pg_proc p WHERE pronamespace = 'pg_catalog'::regnamespace AND proname LIKE '%advisory%'"
    assert set(head.as_operator(sql, database).split()) == ADVISORY_LOCKS | ADVISORY_UNLOCKS


def test_a_new_function_of_postgresql_is_a_difference(head: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Our list without one function is the same as a PostgreSQL with one more."""
    one = "pg_try_advisory_lock(bigint)"
    monkeypatch.setattr(role_catalog, "ADVISORY_LOCKS", ADVISORY_LOCKS - {one})
    with head.engines["owner"].connect() as c:
        for found in (catalog_differences(c, purge_granted=True), role_differences(c, A), lock_rights_differences(c)):
            assert found == [f"unexpected function of PostgreSQL: {one}"]


@pytest.mark.parametrize(
    ("change", "back", "line", "who_sees_it"),
    [
        ("GRANT EXECUTE ON FUNCTION pg_advisory_lock(bigint) TO PUBLIC", "REVOKE EXECUTE ON FUNCTION pg_advisory_lock(bigint) FROM PUBLIC",
         "unexpected EXECUTE grant: PUBLIC pg_advisory_lock(bigint)", {"app", "relay", "purge", "monitor", "agent"}),
        *(
            (f"GRANT EXECUTE ON FUNCTION {f} TO {ROLES[name]}", f"REVOKE EXECUTE ON FUNCTION {f} FROM {ROLES[name]}",
             f"unexpected EXECUTE grant: {ROLES[name]} {f}", {name} - {"inspector"})
            for name, f in (("agent", "pg_try_advisory_xact_lock_shared(integer,integer)"), ("app", "pg_advisory_lock(integer,integer)"),
                            ("inspector", "pg_advisory_xact_lock(bigint)"))
        ),
        ("GRANT EXECUTE ON FUNCTION pg_advisory_xact_lock(integer,integer) TO revenueos_app WITH GRANT OPTION",
         "REVOKE GRANT OPTION FOR EXECUTE ON FUNCTION pg_advisory_xact_lock(integer,integer) FROM revenueos_app",
         "unexpected EXECUTE grant: revenueos_app pg_advisory_xact_lock(integer,integer) WITH GRANT OPTION", {"app"}),
        ("REVOKE EXECUTE ON FUNCTION pg_advisory_xact_lock_shared(integer,integer) FROM revenueos_app",
         "GRANT EXECUTE ON FUNCTION pg_advisory_xact_lock_shared(integer,integer) TO revenueos_app",
         "missing EXECUTE grant: revenueos_app pg_advisory_xact_lock_shared(integer,integer)", {"app"}),
        ("REVOKE EXECUTE ON FUNCTION pg_advisory_xact_lock(integer,integer) FROM revenueos_owner",
         "GRANT EXECUTE ON FUNCTION pg_advisory_xact_lock(integer,integer) TO revenueos_owner",
         "missing EXECUTE grant: the owner of the database pg_advisory_xact_lock(integer,integer)", set()),
    ],
    ids=["PUBLIC", "agent", "app", "inspector", "grant option", "app has less", "owner has less"],
)  # fmt: skip
def test_a_wrong_right_to_advisory_locks_is_found(head: Stack, change: str, back: str, line: str, who_sees_it: set[str]) -> None:
    head.as_operator(change)
    try:
        after = head.s04("after-migration")
        assert after.returncode == 1 and line in after.stderr, after.stderr
        for name in ("app", "relay", "purge", "monitor", "agent"):
            with head.engines[name].connect() as c:
                found = role_differences(c, ROLES[name])
            assert (line in found) == (name in who_sees_it), (name, found)
    finally:
        head.as_operator(back)
    assert head.s04("after-migration").returncode == 0


def test_the_rights_step_fails_for_a_login_that_is_no_superuser(head: Stack, tmp_path: Path) -> None:
    """J-11: PostgreSQL only warns then, and psql ends with 0. A copy of the step, as the owner role, on open rights."""
    copy = tmp_path / "infra/local/s04-operator.sh"
    copy.parent.mkdir(parents=True)
    step = S04_OPERATOR.read_text(encoding="utf-8")
    assert step.count('"${POSTGRES_USER:?}"') == 1
    copy.write_text(step.replace('"${POSTGRES_USER:?}"', "revenueos_owner"), encoding="utf-8")
    copy.chmod(0o755)
    lists = ", ".join(sorted(ADVISORY_LOCKS))
    for database in ("revenueos", "revenueos_test"):
        head.as_operator(f"GRANT EXECUTE ON FUNCTION {lists} TO PUBLIC", database)
    try:
        r = head.script(copy, "lock-rights")
        assert r.returncode == 1 and "lock-rights done" not in r.stdout, r.stderr
        assert "PUBLIC may still execute pg_try_advisory_lock(bigint)" in r.stderr and "NOT as they must be" in r.stderr
        assert "WARNING" in r.stderr, "without the reading back this run would have ended with 0"
    finally:
        assert head.s04("lock-rights").returncode == 0


APP_LOCKS = """  pg_catalog.pg_advisory_xact_lock_shared(integer, integer), pg_catalog.pg_advisory_xact_lock(integer, integer)
  TO revenueos_app;
"""


@pytest.mark.parametrize(
    ("right", "wrong", "too_much"),
    [
        ("  pg_catalog.pg_try_advisory_lock(bigint), ", "  ", "PUBLIC may still execute pg_try_advisory_lock(bigint)"),
        (APP_LOCKS, "  pg_catalog.pg_advisory_lock(integer, integer)," + APP_LOCKS, "revenueos_app may still execute pg_advisory_lock(integer,integer)"),
        (APP_LOCKS, APP_LOCKS.replace(";", ", revenueos_agent;"),
         "revenueos_agent may still execute pg_advisory_xact_lock(integer,integer); "
         "revenueos_agent may still execute pg_advisory_xact_lock_shared(integer,integer)"),
        (APP_LOCKS, APP_LOCKS.replace("  pg_catalog.pg_advisory_xact_lock_shared(integer, integer), ", "  "),
         "revenueos_app may not execute pg_advisory_xact_lock_shared(integer,integer)"),
    ],
    ids=["one function forgotten", "a lock of the session for the app", "the agent too", "the app has less"],
)  # fmt: skip
def test_the_rights_step_refuses_its_own_mistake(head: Stack, tmp_path: Path, right: str, wrong: str, too_much: str) -> None:
    """A copy of the step with a wrong list, on the rights of a new database. It reads them back, names exactly the wrong one,
    and does not say "done"."""
    copy = tmp_path / "infra/local/s04-operator.sh"
    copy.parent.mkdir(parents=True)
    step = S04_OPERATOR.read_text(encoding="utf-8")
    assert step.count(right) == 1
    copy.write_text(step.replace(right, wrong), encoding="utf-8")
    copy.chmod(0o755)
    lists = ", ".join(sorted(ADVISORY_LOCKS))
    for database in ("revenueos", "revenueos_test"):
        head.as_operator(f"GRANT EXECUTE ON FUNCTION {lists} TO PUBLIC; REVOKE EXECUTE ON FUNCTION {lists} FROM revenueos_app, revenueos_owner", database)
    try:
        r = head.script(copy, "lock-rights")
        assert r.returncode == 1 and "lock-rights done" not in r.stdout, r.stderr
        assert "the rights to advisory locks in database revenueos are wrong: " + too_much + "\n" in r.stderr, r.stderr
    finally:
        for database in ("revenueos", "revenueos_test"):
            head.as_operator(f"REVOKE EXECUTE ON FUNCTION {lists} FROM PUBLIC, revenueos_app, revenueos_agent", database)
        assert head.s04("lock-rights").returncode == 0


def test_the_rights_step_names_a_role_with_too_much_and_closes_public(head: Stack) -> None:
    more = "EXECUTE ON FUNCTION pg_advisory_xact_lock_shared(integer,integer)"
    head.as_operator(f"GRANT {more} TO PUBLIC, revenueos_agent")
    try:
        r = head.s04("lock-rights")
        assert r.returncode == 1 and "revenueos_agent may still execute pg_advisory_xact_lock_shared(integer,integer)" in r.stderr
        assert "PUBLIC may" not in r.stderr
    finally:
        head.as_operator(f"REVOKE {more} FROM revenueos_agent")
    assert head.s04("lock-rights").returncode == 0


def test_the_command_without_the_right_to_the_gate_says_so(
    head: Stack, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    monkeypatch.setenv(seed.OWNER_DSN_ENV, head.dsn("owner"))
    right = "EXECUTE ON FUNCTION pg_advisory_xact_lock(integer,integer)"
    head.as_operator(f"REVOKE {right} FROM revenueos_owner")
    try:
        assert seed.main([]) == 2
    finally:
        head.as_operator(f"GRANT {right} TO revenueos_owner")
    said = capsys.readouterr()
    assert said.out == "" and "was not changed, nothing was stored: database error 42501" in said.err
    assert "seed: the rights to advisory locks in this database are not the reviewed ones" in said.err
    assert seed.main([]) == 0


def test_a_database_from_before_the_step(head: Stack, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Newer code, older rights: every program finds it at its start, one command says what is missing, and the step repairs it."""
    monkeypatch.setenv("REVENUEOS_APP_DATABASE_URL", head.dsn("app"))
    assert role_catalog.main(["lock-rights"]) == 0 and capsys.readouterr() == ("", "")
    lists = ", ".join(sorted(ADVISORY_LOCKS))
    for database in ("revenueos", "revenueos_test"):
        head.as_operator(f"GRANT EXECUTE ON FUNCTION {lists} TO PUBLIC", database)
        head.as_operator(f"REVOKE EXECUTE ON FUNCTION {lists} FROM revenueos_app, revenueos_owner", database)
    try:
        for name in ("app", "relay", "purge", "monitor", "agent"):
            with head.engines[name].connect() as c:
                assert len([d for d in role_differences(c, ROLES[name]) if " PUBLIC pg_" in d]) == 16
        assert role_catalog.main(["lock-rights"]) == 1
        said = capsys.readouterr()
        assert said.out == "" and "'s04-operator.sh lock-rights' has not run here" in said.err and "S04_LOCAL_UPGRADE.md" in said.err
        assert len(said.err.splitlines()) == 1
    finally:
        done = head.s04("lock-rights")
    assert done.returncode == 0 and "lock-rights done" in done.stdout, done.stderr
    assert role_catalog.main(["lock-rights"]) == 0
    assert head.s04("after-migration").returncode == 0
    assert head.s04("lock-rights").returncode == 0  # again: no harm
    test = "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) x WHERE proname LIKE '%advisory%' AND proname NOT LIKE '%unlock%' AND x.grantee = 0"
    assert head.as_operator(test, "revenueos").strip() == "0"  # the other database too
    monkeypatch.setenv("REVENUEOS_APP_DATABASE_URL", head.dsn("app").replace(f":{head.port}/", ":1/"))  # nobody answers
    capsys.readouterr()
    assert role_catalog.main(["lock-rights"]) == 2
    said = capsys.readouterr()
    assert said.err and head.pw["app"] not in said.out + said.err


# ---- from 0004 with rows, and back ------------------------------------------------------------------------------


def s03_rows(stack: Stack) -> list[uuid.UUID]:
    """What S03 leaves behind: the rows of S02, operations of each form, and the events of its transitions."""
    tenants = s02_rows(stack)
    for t in tenants:
        goal = new_goal(stack, t).goal
        with tenant_transaction(stack.engines["app"], t) as c:
            for n, key in enumerate(("planning:1", "step:1", "step:3", "failed:999999999")):
                c.execute(
                    text("INSERT INTO goal_operations (tenant_id, goal_id, operation_key, result_digest) VALUES (:t, :g, :k, :d)"),
                    {"t": t, "g": goal, "k": key, "d": HASH if n else None},
                )
            for version, kind, payload in (
                (2, "goal.planning_started", '{"from_status": "accepted", "to_status": "planning"}'),
                (3, "goal.paused", '{"from_status": "planning", "to_status": "paused"}'),
                (4, "goal.resumed", '{"from_status": "paused", "to_status": "planning"}'),
                (5, "goal.failed", '{"from_status": "planning", "to_status": "failed"}'),
            ):
                c.execute(INSERT_LEDGER, event_row(t, goal, event_type=kind, aggregate_version=version) | {"payload": payload})
    return tenants


def all_rows(stack: Stack) -> str:
    return content(stack) + stack.as_operator("SELECT md5(string_agg(x::text, ',' ORDER BY x::text)), count(*) FROM goal_operations x")


def test_upgrade_and_downgrade_keep_every_s03_row(stack: Stack) -> None:
    stack.reset(S03_HEAD)
    tenants = s03_rows(stack)
    rows, image = all_rows(stack), stack.as_operator(IMAGE)
    assert rows.startswith("2:") and "|10:" in rows and rows.strip().endswith("|8")
    up = stack.migrate("upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert stack.version() == HEAD and all_rows(stack) == rows and stack.as_operator(IMAGE) != image
    with stack.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=False) == [] and rls_catalog_problems(c) == []
    # Old goals: no role was stored, nothing is locked, and the agent sees none of them.
    assert stack.as_operator("SELECT count(*) FROM goals WHERE requested_roles IS NOT NULL").strip() == "0"
    assert stack.as_operator("SELECT count(*) FROM tenants WHERE effect_lock").strip() == "0"
    assert run_sql(stack.engines["agent"], "SELECT id FROM goals", tenant=tenants[0]) == 0
    # Only S03 facts, and a goal with its roles: the way back is clean, and it restores grants, policies and constraints.
    stack.as_operator("UPDATE goals SET requested_roles = ARRAY['business_owner']")
    down = stack.migrate("downgrade", S03_HEAD)
    assert down.returncode == 0, down.stderr
    assert all_rows(stack) == rows and stack.as_operator(IMAGE) == image
    assert run_sql(stack.engines["agent"], "SELECT id FROM goals", tenant=tenants[0]) == DENIED
    assert run_sql(stack.engines["app"], "SELECT id FROM tenants FOR SHARE", tenant=tenants[0]) == DENIED
    again = stack.migrate("upgrade", "head")
    assert again.returncode == 0 and all_rows(stack) == rows
    with stack.engines["owner"].connect() as c:
        assert catalog_differences(c, purge_granted=False) == []


EVENTS = {
    "goal.plan_accepted": "m0005_down_no_new_event", "goal.blocked": "m0005_down_no_new_event",
    "goal.budget_paused": "m0005_down_no_new_event", "goal.budget_expired": "m0005_down_no_new_event",
    "goal.resumed paused_budget": "m0005_down_no_new_origin", "goal.failed running": "m0005_down_no_new_origin",
    "goal.failed blocked": "m0005_down_no_new_origin",
}  # fmt: skip
STATES = {
    "running": None, "blocked": "running", "paused_budget": "planning", "paused": "running",
}  # fmt: skip


@pytest.mark.parametrize(
    ("fact", "guard"),
    [
        ("run", "m0005_down_no_run"),
        ("plan", "m0005_down_no_plan"),
        ("day", "m0005_down_no_day"),
        ("month", "m0005_down_no_month"),
        *((f"key {k}", "goal_operations_key_form") for k in ("used:plan:1", "plan_accepted:1", "blocked:2", "budget_paused:1")),
        *((f"state {s}", "m0005_down_no_new_state") for s in STATES),
        *((f"event {e}", g) for e, g in EVENTS.items()),
    ],
)
def test_downgrade_refuses_while_s04_facts_exist(blank: Stack, fact: str, guard: str) -> None:
    """A call, a settlement, a tool call and a decision need a run, so the guard of the runs speaks for them first."""
    goal, app = new_goal(blank, seed_tenant(blank.engines["owner"])), blank.engines["app"]
    kind, _, value = fact.partition(" ")
    if kind == "run":
        add_run(blank, goal)
    elif kind == "state":
        sql = "UPDATE goals SET status = :s, interrupted_status = :i, row_version = 2, status_entered_at = now()"
        assert run_sql(app, sql, {"s": value, "i": STATES[value]}, goal.tenant, commit=True) == 1
    elif kind == "event":
        event_type, _, origin = value.partition(" ")
        payload = f'{{"from_status": "{origin or "planning"}", "to_status": "x"}}'
        with tenant_transaction(app, goal.tenant) as c:
            c.execute(INSERT_LEDGER, event_row(goal.tenant, goal.goal, event_type=event_type, aggregate_version=2) | {"payload": payload})
    else:
        row: dict[str, Any] = {"tenant_id": goal.tenant, "goal_id": goal.goal}
        window = {"window_start": "2026-12-26T18:30:00Z"}
        table, row = {
            "plan": ("goal_plans", row | {"plan_no": 1, "plan": "{}"}),
            "day": ("spend_days", {"tenant_id": goal.tenant} | window),
            "month": ("spend_months", window),
            "key": ("goal_operations", row | {"operation_key": value}),
        }[kind]
        assert run_sql(app, insert(table, row), row, goal.tenant, commit=True) == 1
    before = blank.as_operator(IMAGE)
    down = blank.migrate("downgrade", S03_HEAD)
    assert down.returncode != 0 and guard in down.stderr, down.stderr[-600:]
    assert blank.as_operator(IMAGE) == before and blank.version() == HEAD
