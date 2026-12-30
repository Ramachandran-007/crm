"""S04-SEC-09, -12 and -15, S04-SPEND-01 and -07, the parts that the DATABASE enforces: migration 0005 and the role
``revenueos_agent``, on a throwaway cluster. GATE, EXIT.

Expectations are written by hand from S04-ratified section 2 (D-61) and S04_PLANNER_DESIGN.md sections 5, 7, 9.3, 14 and 16
(negative cases N4-05, -06, -24, -25, -26, -29, -33, -35, -36). No product code runs here except the migration and the operator
steps. The agent string goes to no process that holds another string (section 2.1), so the gate's own test process never gets it:
here it belongs to a scratch database.

The limits of 150 s and 450 s are in the database, so the tests move the stored times, as the operator, and never the limit
(design section 17.3). Every move leaves 9 seconds or more to the limit, so a slow machine does not change a result.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import permutations
from zoneinfo import ZoneInfo, available_timezones

import pytest
from psycopg.types.json import Jsonb

from security._db import insert_sql, run
from security._rows import build_row
from security._s02 import (
    AGENT, AGENT_READ, APP, APP_RUN, MONITOR, PURGE, RELAY, RUN_KEY, S03_GRANTS, S03_ROLE_POLICIES, S03_TENANT_POLICIES, S04_TABLES,
    live_grants, live_policies, pinned_problems, rolled_back,
)
from security._s02_checks import CHECK, DENIED, FOREIGN_KEY, expect
from security._scratch import HEAD, S03, TA, TB, TS, Database, scratch_cluster

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
UNIQUE = "23505"
OLD_TABLES = ("alembic_version", "audit_log", "consumer_inbox", "domain_events", "goal_operations", "goal_requests", "goals",
              "outbox_events", "tenants")
TABLES = (*OLD_TABLES, *S04_TABLES)
APPEND_ONLY = ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions")
PLAN = Jsonb({"tasks": []})


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture(scope="module")
def scratch() -> Iterator:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def s03(scratch) -> Database:
    """Schema 0004 with rows of an active, a second active and a suspended tenant in every table. A template only."""
    db = scratch.new().make_s01()
    db.suspended_tenant()
    db.goal(TS, ledger=False)
    p = db.migrate("upgrade", S03)
    assert p.returncode == 0, p.stderr[-600:]
    assert db.step("step-b").returncode == 0
    for tenant in (TA, TB, TS):
        event, goal = (uuid.UUID(db.one(f"SELECT id FROM {t} WHERE tenant_id = '{tenant}'")) for t in ("outbox_events", "goals"))
        for table in ("consumer_inbox", "audit_log", "goal_operations"):
            db.insert(table, build_row(table, tenant, {"domain_events": event, "goals": goal}))
    return db


@pytest.fixture(scope="module")
def head(scratch, s03) -> Database:
    """The same rows after 0005, none of S04. A template only."""
    return scratch.new(s03.name).make_head()


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------
def _goal(db: Database, tenant: uuid.UUID, text: str = "Synthetic goal text") -> uuid.UUID:
    goal = build_row("goals", tenant) | {"original_intent": text}
    db.insert("goals", goal)
    return goal["id"]


def _run(db: Database, tenant: uuid.UUID, goal: uuid.UUID, *, age: int = 0, phase: str = "task:1:1", run_no: int = 1) -> dict:
    """A run that was reserved ``age`` seconds ago; it ends 450 s after its reservation. Returns its key."""
    row = build_row("agent_runs", tenant, {"goals": goal}) | {"phase": phase, "run_no": run_no}
    if phase == "plan":
        row["agent"] = "revenue_director"
    db.insert("agent_runs", row)
    key = {k: row[k] for k in RUN_KEY}
    if age:
        db.sql(f"UPDATE agent_runs SET created_at = t.at, expires_at = t.at + interval '450 seconds' "
               f"FROM (SELECT clock_timestamp() - interval '{age} seconds' AS at) t WHERE {_where(key, 'agent_runs.')};")
    return key


def _where(key: dict, prefix: str = "") -> str:
    return " AND ".join(f"{prefix}{k} = '{v}'" for k, v in key.items())


def _call(db: Database, key: dict, *, age: int = 0, by: str = "agent", finished: bool = False) -> None:
    db.insert("model_calls", key | {"claimed_by": by})
    db.sql(f"UPDATE model_calls SET started_at = clock_timestamp() - interval '{age} seconds' WHERE {_where(key)};")
    if finished:
        db.sql(f"UPDATE model_calls SET finished_at = clock_timestamp(), outcome = 'invalid', refusal_code = 'schema', "
               f"tokens_in = 1, tokens_out = 1 WHERE {_where(key)};")


def _settle(db: Database, key: dict, outcome: str = "not_started", charged: int = 0) -> None:
    db.insert("usage_settlements", key | {"outcome": outcome, "reserved_minor": 410, "charged_minor": charged})


def _insert(conn, table: str, row: dict):
    return run(conn, *insert_sql(table, row))


@pytest.fixture(scope="module")
def staged(scratch, head) -> tuple[Database, dict[str, uuid.UUID]]:
    """One goal per state of a run (S04-ratified section 2), each with a plan and a tool result. TB has an open run too, and the
    suspended tenant only a closed one. A template only: ``staged[1]`` names the goals."""
    db = scratch.new(head.name)
    goals = {}
    for name in ("no-run", "open", "claimed", "finished", "settled", "expired", "lost"):
        goals[name] = _goal(db, TA, f"text of {name}")
    goals["open-of-b"], goals["expired-of-s"] = _goal(db, TB, "text of open-of-b"), _goal(db, TS, "text of expired-of-s")
    for name, goal in goals.items():
        tenant = TB if name == "open-of-b" else TS if name == "expired-of-s" else TA
        db.insert("goal_plans", build_row("goal_plans", tenant, {"goals": goal}))
        if name == "no-run":
            continue
        key = _run(db, tenant, goal, age={"expired": 459, "expired-of-s": 459, "claimed": 20, "lost": 200}.get(name, 5))
        db.insert("tool_calls", build_row("tool_calls", tenant, {"goals": goal}))
        if name in ("claimed", "finished", "lost"):
            _call(db, key, age={"claimed": 15, "finished": 4, "lost": 159}[name], finished=name == "finished")
        elif name == "settled":
            _call(db, key, by="settlement")
            _settle(db, key)
    return db, goals


OPEN = {"open", "claimed"}
AGENT_TABLES = {"agent_runs": "goal_id", "goals": "id", "goal_plans": "goal_id", "tool_calls": "goal_id"}


def _agent_sees_open_runs_only(db: Database, goals: dict[str, uuid.UUID]) -> None:
    """S04-ratified section 2.1, column "Rows". Every tenant setting that the process can choose for itself."""
    names = {goal: name for name, goal in goals.items()}
    agent = db.connect("agent")
    try:
        for context, want in ((None, set()), (TA, OPEN), (TB, {"open-of-b"}), (TS, set()), (uuid.uuid4(), set())):
            with rolled_back(agent, context):
                for table, column in AGENT_TABLES.items():
                    out = run(agent, f"SELECT {column} FROM {table}")
                    expect(out, what=table)
                    seen = [names.get(r[0], "a goal without a run") for r in out.rows]
                    assert sorted(seen) == sorted(want), f"{table} in context {context}: {seen}"
                tenants = run(agent, "SELECT id FROM tenants")
                assert tenants.rows == ([(context,)] if want else []), f"tenants in context {context}: {tenants}"
    finally:
        agent.close()


# ---------------------------------------------------------------------------
# S04-SEC-15: the catalog, and what the agent role reads
# ---------------------------------------------------------------------------
@sec(15)
@pytest.mark.parametrize(
    ("mutation", "names"),
    [("GRANT UPDATE ON goal_plans TO revenueos_app", (APP, "goal_plans", "UPDATE")),
     ("GRANT UPDATE (release_hash) ON agent_runs TO revenueos_app", (APP, "agent_runs", "release_hash")),
     ("GRANT DELETE ON usage_settlements TO revenueos_app", (APP, "usage_settlements", "DELETE")),
     ("GRANT INSERT (used_minor) ON spend_days TO revenueos_app", (APP, "spend_days", "used_minor", "INSERT")),
     ("GRANT INSERT (created_at) ON usage_settlements TO revenueos_app", (APP, "usage_settlements", "created_at", "INSERT")),
     ("GRANT UPDATE (requested_roles) ON goals TO revenueos_app", (APP, "goals", "requested_roles")),
     ("GRANT UPDATE (status) ON tenants TO revenueos_app", (APP, "tenants", "status")),
     ("GRANT SELECT (requested_by) ON goals TO revenueos_agent", (AGENT, "goals", "requested_by")),
     ("GRANT SELECT (charged_minor) ON usage_settlements TO revenueos_agent", (AGENT, "usage_settlements", "charged_minor")),
     ("GRANT INSERT (started_at) ON model_calls TO revenueos_agent", (AGENT, "model_calls", "started_at")),
     ("GRANT SELECT (used_minor) ON spend_months TO revenueos_monitor", (MONITOR, "spend_months", "used_minor")),
     ("CREATE POLICY extra ON goal_plans USING (true)", ("goal_plans", "extra")),
     ("DROP POLICY goals_agent_open ON goals", ("goals_agent_open",)),
     ("DROP POLICY model_calls_agent_recent ON model_calls", ("model_calls_agent_recent",)),
     ("ALTER POLICY spend_months_app ON spend_months TO PUBLIC", ("spend_months_app",)),
     ("ALTER ROLE revenueos_agent CONNECTION LIMIT 6", (AGENT,))],
    ids=["app-updates-plans", "app-updates-runs", "app-deletes-settlements", "app-inserts-an-amount", "app-dates-a-settlement",
         "app-updates-roles", "app-updates-tenant-status", "agent-reads-requester", "agent-reads-charge", "agent-sets-claim-time", "monitor-reads-the-month",
         "plans-of-all-tenants", "open-run-rule-dropped", "recent-rule-dropped", "month-for-everybody", "connection-limit"],
)
def test_catalog_checks_name_each_change(scratch, head, mutation, names) -> None:
    """S04-SEC-15, mutations: our own list and the operator's comparison both notice one change, and name it."""
    db = scratch.new(head.name)
    assert pinned_problems(db) == []
    db.sql(f"{mutation};")
    try:
        problems, operator = pinned_problems(db), db.step("agent-after")
    finally:
        db.sql("ALTER ROLE revenueos_agent CONNECTION LIMIT 5;")
    assert problems and all(any(n in p for p in problems) for n in names), problems
    assert operator.returncode == 1 and all(n in operator.stderr for n in names), operator.stderr[-600:]


def _hidden_ways(db: Database) -> list[list[str]]:
    """Ways to tenant rows that are neither a grant nor a policy."""
    return db.sql(
        "SELECT 'function', p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace UNION ALL "
        "SELECT 'trigger', t.tgname::text FROM pg_trigger t WHERE NOT t.tgisinternal UNION ALL "
        "SELECT 'rule or view', c.relname::text FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND "
        "  (c.relkind IN ('v', 'm', 'f') OR c.relhasrules) UNION ALL "
        "SELECT 'row security off', c.relname::text FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r' "
        "  AND c.relname <> 'alembic_version' AND NOT (c.relrowsecurity AND c.relforcerowsecurity) UNION ALL "
        "SELECT 'bypassrls', rolname::text FROM pg_roles WHERE rolbypassrls AND rolname ~ '^revenueos_' AND NOT rolsuper")


@sec(15)
def test_no_function_trigger_or_view_reaches_tenant_rows(scratch, head) -> None:
    """S04-SEC-15: the month cap is kept without a role or function that reads all tenants, and ``tenants.effect_lock`` has no
    trigger. Mutations: a SECURITY DEFINER sum, a trigger, and a table without FORCE."""
    db = scratch.new(head.name)
    assert _hidden_ways(db) == []
    db.sql("CREATE FUNCTION all_spent() RETURNS numeric LANGUAGE sql SECURITY DEFINER AS 'SELECT sum(used_minor) FROM spend_days';")
    assert [w for w, _ in _hidden_ways(db)] == ["function"]
    db.sql("DROP FUNCTION all_spent(); ALTER TABLE spend_months NO FORCE ROW LEVEL SECURITY;")
    assert _hidden_ways(db) == [["row security off", "spend_months"]]


def _columns(db: Database, table: str) -> list[str]:
    return [c for (c,) in db.sql(f"SELECT attname FROM pg_attribute WHERE attrelid = 'public.{table}'::regclass AND attnum > 0 "
                                 "AND NOT attisdropped ORDER BY attnum")]


def _agent_reads_exactly_its_columns(db: Database) -> None:
    agent = db.connect("agent")
    try:
        for table in TABLES:
            listed = AGENT_READ.get(table, ())
            for column in _columns(db, table):
                with rolled_back(agent, TA):
                    out = run(agent, f"SELECT {column} FROM {table}")
                    expect(out, sqlstate=None if column in listed else DENIED, what=f"{table}.{column}")
                    assert bool(out.rows) is (column in listed), f"{table}.{column}: no row, so nothing was shown"
            for whole in ("*", table, f"row_to_json({table})"):
                with rolled_back(agent, TA):
                    expect(run(agent, f"SELECT {whole} FROM {table}"), sqlstate=DENIED, what=f"{table}: {whole}")
    finally:
        agent.close()


@sec(15)
def test_agent_reads_only_its_columns(scratch, staged) -> None:
    """S04-SEC-15, N4-05, N4-36: a listed column of an open run is shown, every other column of every table is 42501; so never a
    requester, a role, an amount, a settlement, a counter, a decision, an event or a stored answer."""
    db = scratch.new(staged[0].name)
    _agent_reads_exactly_its_columns(db)
    for table, column in (("goals", "requested_roles"), ("model_calls", "answer"), ("agent_runs", "estimate_minor"),
                          ("audit_log", "actor_id"), ("policy_decisions", "on_behalf_of")):
        db.sql(f"GRANT SELECT ({column}) ON {table} TO revenueos_agent;")
        with pytest.raises(AssertionError, match=f"{table}.{column}"):
            _agent_reads_exactly_its_columns(db)
        db.sql(f"REVOKE SELECT ({column}) ON {table} FROM revenueos_agent;")


@sec(15)
def test_agent_sees_open_runs_only(scratch, staged) -> None:
    """S04-SEC-15 (SR-133), N4-24, N4-36: whatever tenant the process sets, it sees only goals whose run is open. No run, a
    finished or settled call, an end time that has passed and a call older than 150 s all close it."""
    _agent_sees_open_runs_only(scratch.new(staged[0].name), staged[1])


@sec(15)
@pytest.mark.parametrize("table", [*AGENT_TABLES, "tenants"])
def test_without_the_open_run_rule_the_agent_sees_more(scratch, staged, table) -> None:
    """N4-26, mutation: one of the five policies removed, and the check above fails at that table."""
    db = scratch.new(staged[0].name)
    db.sql(f"DROP POLICY {table}_agent_open ON {table};")
    with pytest.raises(AssertionError, match=f"^{table} in context|^agent_runs in context"):
        _agent_sees_open_runs_only(db, staged[1])


@sec(15)
def test_agent_sees_calls_of_the_last_450_seconds(scratch, head) -> None:
    """S04-ratified section 2.1: ``model_calls`` for 450 s, also a finished one and one that a settlement closed; nothing older."""
    db = scratch.new(head.name)
    young, old, settled = (_goal(db, TA) for _ in range(3))
    _call(db, _run(db, TA, young, age=445), age=440, finished=True)
    _call(db, _run(db, TA, old, age=465), age=459)
    key = _run(db, TA, settled)
    _call(db, key, by="settlement")
    _settle(db, key)
    agent = db.connect("agent")
    try:
        for context, want in ((None, set()), (TA, {(young, "agent"), (settled, "settlement")}), (TB, set())):
            with rolled_back(agent, context):
                assert set(run(agent, "SELECT goal_id, claimed_by FROM model_calls").rows) == want, context
    finally:
        agent.close()


@sec(15)
def test_the_limits_are_not_stopped_by_an_open_transaction(scratch, head) -> None:
    """Design section 14: ``clock_timestamp()`` and not ``now()``. A run ends while the agent keeps its transaction open."""
    db = scratch.new(head.name)
    key = _run(db, TA, _goal(db, TA))
    agent = db.connect("agent")
    try:
        with rolled_back(agent, TA):
            assert len(run(agent, "SELECT original_intent FROM goals").rows) == 1
            db.sql(f"UPDATE agent_runs SET expires_at = clock_timestamp() + interval '2 seconds' WHERE {_where(key)};")
            assert len(run(agent, "SELECT original_intent FROM goals").rows) == 1, "vacuous: it ended before the second look"
            agent.execute("SELECT pg_sleep(2.2)")
            assert run(agent, "SELECT original_intent FROM goals").rows == []
            assert _insert(agent, "model_calls", key | {"claimed_by": "agent"}).sqlstate == DENIED
    finally:
        agent.close()


# ---------------------------------------------------------------------------
# S04-SEC-15, S04-SEC-12: what the agent role writes
# ---------------------------------------------------------------------------
@sec(15)
@sec(12)
def test_agent_claims_only_an_open_run(scratch, head) -> None:
    """N4-06, N4-25, N4-33: one claim per run; none for a run that does not exist, is settled, has ended or has less than 150 s left,
    or belongs to another tenant than the one that is set; and never in the name of the settlement."""
    db = scratch.new(head.name)
    cases = {}
    for name, age in (("open", 0), ("enough-left", 290), ("too-late", 309), ("expired", 459), ("settled", 0), ("next-run", 0)):
        cases[name] = _run(db, TA, _goal(db, TA), age=age)
    _call(db, cases["settled"], by="settlement")
    _settle(db, cases["settled"])
    of_b = _run(db, TB, _goal(db, TB))
    refused = {
        "too-late": cases["too-late"], "expired": cases["expired"], "settled": cases["settled"], "of another tenant": of_b,
        "no such run": cases["open"] | {"run_no": 2}, "no such phase": cases["open"] | {"phase": "plan"},
        "no such goal": cases["open"] | {"goal_id": uuid.uuid4()}, "goal of another tenant": of_b | {"tenant_id": TA},
    }
    agent = db.connect("agent")
    try:
        for name in ("open", "enough-left"):
            with rolled_back(agent, TA):
                expect(_insert(agent, "model_calls", cases[name] | {"claimed_by": "agent"}), rowcount=1, what=name)
                again = _insert(agent, "model_calls", cases[name] | {"claimed_by": "agent"})
                assert again.sqlstate == UNIQUE, f"{name} a second time: {again}"
        for what, key in refused.items():
            with rolled_back(agent, TA):
                expect(_insert(agent, "model_calls", key | {"claimed_by": "agent"}), sqlstate=DENIED, what=what)
        for context, by, extra in ((None, "agent", {}), (TB, "agent", {}), (TA, "settlement", {}), (TA, "agent", {"started_at": "2020-01-01"}),
                                   (TA, "agent", {"started_at": "2099-01-01"}), (TA, "agent", {"outcome": "stopped"}),
                                   (TA, "agent", {"tokens_in": 1})):
            with rolled_back(agent, context):
                expect(_insert(agent, "model_calls", cases["open"] | {"claimed_by": by} | extra), sqlstate=DENIED, what=f"{context} {by} {extra}")
    finally:
        agent.close()
    assert db.one("SELECT count(*) FROM model_calls") == "1"


FINISH = "UPDATE model_calls SET finished_at = clock_timestamp(), outcome = 'invalid', refusal_code = 'schema', tokens_in = 5, tokens_out = 7"


@sec(15)
def test_agent_finishes_a_call_once_and_in_time(scratch, head) -> None:
    """N4-06, N4-25: finished once, only its own claim, only within 150 s after it, and never with a time that has not come."""
    db = scratch.new(head.name)
    keys = {}
    for name, age, by in (("mine", 5, "agent"), ("nearly late", 140, "agent"), ("late", 159, "agent"), ("settlement", 0, "settlement")):
        keys[name] = _run(db, TA, _goal(db, TA), age=age + 1)
        _call(db, keys[name], age=age, by=by)
    of_b = _run(db, TB, _goal(db, TB))
    _call(db, of_b)
    agent = db.connect("agent")
    try:
        for name, key, context, rows in (("mine", keys["mine"], TA, 1), ("nearly late", keys["nearly late"], TA, 1),
                                         ("late", keys["late"], TA, 0), ("settlement", keys["settlement"], TA, 0),
                                         ("of B in context A", of_b, TA, 0), ("no context", keys["mine"], None, 0)):
            with rolled_back(agent, context):
                expect(run(agent, f"{FINISH} WHERE {_where(key)}"), rowcount=rows, what=name)
                expect(run(agent, f"{FINISH} WHERE {_where(key)}"), rowcount=0, what=f"{name}, a second time")
        mine = _where(keys["mine"])
        for what, statement in {
            "no end": "UPDATE model_calls SET outcome = 'stopped'",
            "an end in the future": FINISH.replace("clock_timestamp()", "clock_timestamp() + interval '60 seconds'"),
            "an end before the start": FINISH.replace("clock_timestamp()", "clock_timestamp() - interval '60 seconds'"),
            "no outcome": "UPDATE model_calls SET finished_at = clock_timestamp()",
            "tokens before the end": "UPDATE model_calls SET tokens_in = 1",
            "a new start": f"{FINISH}, started_at = clock_timestamp()",
            "another claimer": f"{FINISH}, claimed_by = 'settlement'",
            "another run": f"{FINISH}, run_no = 2",
            "its answer read back": f"{FINISH} WHERE {mine} RETURNING tokens_in --",
        }.items():
            with rolled_back(agent, TA):
                expect(run(agent, f"{statement} WHERE {mine}"), sqlstate=DENIED, what=what)
        # what one finished call can hold: a valid structure or a code, never a text that was refused (design section 5.4)
        answer = {"answer": Jsonb({"summary": "x"})}
        for what, values in {
            "valid without an answer": {"outcome": "valid"},
            "invalid with an answer": {"outcome": "invalid", "refusal_code": "schema"} | answer,
            "stopped with an answer": {"outcome": "stopped"} | answer,
            "invalid without a code": {"outcome": "invalid"},
            "a sentence as code": {"outcome": "invalid", "refusal_code": "The model said no."},
            "an outcome of its own": {"outcome": "completed"},
            "negative tokens": {"outcome": "stopped", "tokens_in": -1},
            "an answer that is no object": {"outcome": "valid", "answer": Jsonb([1])},
            "an answer above the limit": {"outcome": "valid", "answer": Jsonb({"summary": "x" * 25_000})},
        }.items():
            with rolled_back(agent, TA):
                sets = ", ".join(f"{c} = %({c})s" for c in values)
                out = run(agent, f"UPDATE model_calls SET finished_at = clock_timestamp(), {sets} WHERE {mine}", values)
                expect(out, sqlstate=CHECK, what=what)
                assert "x" * 20 not in out.detail, "the CHECK error shows the answer"
        with rolled_back(agent, TA):
            expect(run(agent, f"UPDATE model_calls SET finished_at = clock_timestamp(), outcome = 'valid', answer = %(a)s WHERE {mine}",
                       {"a": answer["answer"]}), rowcount=1, what="control: a valid answer")
    finally:
        agent.close()
    assert db.one("SELECT count(*) FROM model_calls WHERE finished_at IS NOT NULL") == "0"


@sec(15)
@sec(12)
def test_agent_writes_nothing_else(scratch, staged) -> None:
    """N4-05, S04-SEC-12: no run, goal, plan, event, settlement, counter or decision; no DELETE anywhere; no other role; and at most
    five connections. The limits of the role are defaults, not rights, so the session switches them off first."""
    db = scratch.new(staged[0].name)
    image = "SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {} t"
    before = {t: db.one(image.format(t)) for t in TABLES}
    finish = {("model_calls", c) for c in ("finished_at", "outcome", "refusal_code", "tokens_in", "tokens_out", "answer")}
    statements = [f"SET ROLE {r}" for r in (APP, RELAY, PURGE, MONITOR, "revenueos_owner")]
    statements += ["CREATE TABLE sec_probe (x int)", "CREATE TEMP TABLE sec_probe (x int)", "CREATE SCHEMA sec_probe",
                   "CREATE FUNCTION sec_probe() RETURNS int LANGUAGE sql AS 'select 1'"]
    for t in TABLES:
        statements += [f"INSERT INTO {t} DEFAULT VALUES", f"DELETE FROM {t}", f"TRUNCATE {t} CASCADE", f"SELECT 1 FROM {t} FOR UPDATE",
                       f"LOCK TABLE {t} IN ACCESS EXCLUSIVE MODE",
                       *(f"UPDATE {t} SET {c} = NULL" for c in _columns(db, t) if (t, c) not in finish)]
    statements.remove("SELECT 1 FROM model_calls FOR UPDATE")  # its one UPDATE right permits this lock
    agent = db.connect("agent")
    others = []
    try:
        for name, value in (("statement_timeout", "15s"), ("lock_timeout", "5s"), ("idle_in_transaction_session_timeout", "15s")):
            assert agent.execute(f"SHOW {name}").fetchone() == (value,)
            agent.execute(f"SET {name} = 0")
        for statement in statements:
            for context in (None, TA):
                with rolled_back(agent, context):
                    expect(run(agent, statement), sqlstate=DENIED, what=statement)
        others += [db.connect("agent") for _ in range(4)]
        with pytest.raises(Exception, match="too many connections"):
            db.connect("agent").close()
    finally:
        for conn in (agent, *others):
            conn.close()
    assert {t: db.one(image.format(t)) for t in TABLES} == before


@sec(15)
@spend(1)
def test_a_settled_run_is_never_claimed(scratch, head) -> None:
    """N4-33: the agent opened its transaction before the settlement, with either isolation level; or it waits for a settlement that
    is not committed yet. Every time the claim is refused, and one row is left: that of the settlement."""
    db = scratch.new(head.name)
    app, agent = db.connect("app"), db.connect("agent")
    try:
        for level in ("READ COMMITTED", "REPEATABLE READ"):
            key = _run(db, TA, _goal(db, TA))
            agent.execute(f"BEGIN ISOLATION LEVEL {level}")
            agent.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TA),))
            assert (key["goal_id"],) in run(agent, "SELECT goal_id FROM agent_runs").rows, "vacuous: the run was not open before"
            app.execute("BEGIN")
            app.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TA),))
            expect(_insert(app, "model_calls", key | {"claimed_by": "settlement"}), rowcount=1, what="settlement")
            expect(_insert(app, "usage_settlements", key | {"outcome": "not_started", "reserved_minor": 410, "charged_minor": 0}),
                   rowcount=1, what="settlement")
            app.execute("COMMIT")
            out = _insert(agent, "model_calls", key | {"claimed_by": "agent"})
            assert out.sqlstate in (DENIED, UNIQUE), f"{level}: {out}"
            agent.execute("ROLLBACK")
            assert db.sql(f"SELECT claimed_by FROM model_calls WHERE {_where(key)}") == [["settlement"]], level
        # not committed yet: the claim waits for the settlement, up to the lock limit of the role
        key = _run(db, TA, _goal(db, TA))
        app.execute("BEGIN")
        app.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TA),))
        expect(_insert(app, "model_calls", key | {"claimed_by": "settlement"}), rowcount=1, what="settlement")
        with rolled_back(agent, TA):
            agent.execute("SET LOCAL lock_timeout = '300ms'")
            assert _insert(agent, "model_calls", key | {"claimed_by": "agent"}).sqlstate == "55P03", "the claim did not wait"
        app.execute("ROLLBACK")
        with rolled_back(agent, TA):
            expect(_insert(agent, "model_calls", key | {"claimed_by": "agent"}), rowcount=1, what="control: no settlement, so a claim")
    finally:
        app.close()
        agent.close()


ZONES = ("Asia/Kolkata", "UTC", "America/Los_Angeles", "Pacific/Auckland", "Pacific/Kiritimati", "Etc/GMT+12", "Asia/Kathmandu", "America/St_Johns")
INSTANTS = [datetime(2027, *t, tzinfo=UTC) for t in ((3, 10, 6), (3, 10, 18, 31), (4, 4, 14), (6, 30, 23, 59), (12, 31, 20))]


def _windows(now: datetime, zone: str) -> tuple[datetime, datetime]:
    """By hand, not through the product: the start of the local day and of the local month."""
    day = now.astimezone(ZoneInfo(zone)).replace(hour=0, minute=0, second=0, microsecond=0)
    return day.astimezone(UTC), day.replace(day=1).astimezone(UTC)


@sec(16)
@spend(7)
@pytest.mark.S04_SPEND_06
def test_two_time_zones_do_not_double_a_cap(scratch, staged) -> None:
    """Two processes with different REVENUEOS_SPEND_WINDOW_TZ: the second reservation at the same moment is refused by the database, for
    each pair of zones, except where one of them is in the next month already, which has a cap of its own."""
    app = scratch.new(staged[0].name).connect("app")

    def book(now: datetime, zone: str) -> list:
        day, month = _windows(now, zone)
        return [
            run(app, "INSERT INTO spend_days (tenant_id, window_start) VALUES (%s, %s) ON CONFLICT (tenant_id, window_start) DO NOTHING", (TA, day)),
            run(app, "INSERT INTO spend_months (window_start) VALUES (%s) ON CONFLICT (window_start) DO NOTHING", (month,)),
        ]

    refused = 0
    try:
        for now in INSTANTS:
            for one, two in permutations(ZONES, 2):
                with rolled_back(app, TA):
                    assert all(r.sqlstate is None for r in book(now, one)), (now, one)
                    states = {r.sqlstate for r in book(now, two)} - {None, "25P02"}  # after an error the transaction takes nothing more
                same_month = now.astimezone(ZoneInfo(one)).month == now.astimezone(ZoneInfo(two)).month
                assert states == {UNIQUE} or not (states or same_month), (now, one, two, states)
                refused += bool(states)
    finally:
        app.close()
    assert refused > 200, "vacuous"


@spend(7)
@pytest.mark.S04_SPEND_06
def test_no_zone_gets_two_days_with_one_key(scratch, staged) -> None:
    """The other side of the rule: in every zone, each day and each month of two years, changes of the clock included, has a key of its
    own. The expression is read from the live index."""
    db = scratch.new(staged[0].name)
    days = [datetime(2027, 1, 1) + timedelta(days=n) for n in range(731)]
    zones = sorted(available_timezones())
    assert len(zones) > 400, "vacuous"
    conn = db.connect("app")
    try:
        for index, only in (("spend_days_one_zone", days), ("spend_months_one_zone", [d for d in days if d.day == 1])):
            key = run(conn, "SELECT pg_get_expr(indexprs, indrelid) FROM pg_index WHERE indexrelid = %s::regclass AND indisunique", (index,)).rows[0][0]
            for zone in zones:
                starts = [d.replace(tzinfo=ZoneInfo(zone)).astimezone(UTC) for d in only]
                got = run(conn, f"SELECT count(*), count(DISTINCT {key}) FROM unnest(%s::timestamptz[]) AS w (window_start)", (starts,))
                assert got.rows == [(len(only), len(only))], (index, zone, got)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# S04-SEC-09, -12, -15 and SPEND-07: what the app role writes
# ---------------------------------------------------------------------------
@sec(9)
@sec(12)
@sec(15)
@spend(7)
def test_app_role_only_adds_rows(scratch, staged) -> None:
    """S04-SEC-09, -12, -15: ledger, runs, plans, tool calls and decisions are append-only by right, not only by code. Of the two
    counters the app role changes the number and nothing else, and it cannot start one at an amount. It never changes the roles of
    the person (section 7.3), nor any time of a run or a call: they are the base of the agent's limits."""
    db = scratch.new(staged[0].name)
    db.sql(f"INSERT INTO spend_days (tenant_id, window_start) VALUES ('{TA}', '2026-01-01'); "
           "INSERT INTO spend_months (window_start) VALUES ('2026-01-01');")
    app = db.connect("app")
    try:
        for table in S04_TABLES:
            for column in _columns(db, table):
                allowed = column == "used_minor"
                with rolled_back(app, TA):
                    expect(run(app, f"UPDATE {table} SET {column} = {column}"), sqlstate=None if allowed else DENIED, rowcount=1 if allowed else None,
                           what=f"UPDATE {table}.{column}")
            for statement in (f"DELETE FROM {table}", f"TRUNCATE {table} CASCADE"):
                with rolled_back(app, TA):
                    expect(run(app, statement), sqlstate=DENIED, what=statement)
        for table in APPEND_ONLY:  # no lock either: that right needs an UPDATE right
            with rolled_back(app, TA):
                expect(run(app, f"SELECT 1 FROM {table} FOR UPDATE"), sqlstate=DENIED, what=f"lock {table}")
        for statement in ("UPDATE goals SET requested_roles = ARRAY['business_owner']", "UPDATE goals SET requested_roles = NULL",
                          "UPDATE goals SET max_model_spend_minor = 1", "UPDATE goals SET requested_by = 'x'"):
            with rolled_back(app, TA):
                expect(run(app, statement), sqlstate=DENIED, what=statement)
        # the times and the result of a call come from the database and from the agent role
        run_row, call = build_row("agent_runs", TA, {"goals": staged[1]["no-run"]}), build_row("model_calls", TA, {"goals": staged[1]["no-run"]})
        assert set(run_row) == set(APP_RUN)
        with rolled_back(app, TA):
            expect(_insert(app, "agent_runs", run_row), rowcount=1, what="control: a run")
            expect(_insert(app, "model_calls", call), rowcount=1, what="control: a claim of the settlement")
            times = run(app, "SELECT extract(epoch FROM expires_at - created_at) <= 450 AND expires_at > clock_timestamp() + interval '440 seconds' "
                             f"FROM agent_runs WHERE goal_id = '{staged[1]['no-run']}'")
            assert times.rows == [(True,)], "a run ends 450 s after its reservation"
        for table, row, extra in (("agent_runs", run_row, {"expires_at": "2099-01-01"}), ("agent_runs", run_row, {"created_at": "2020-01-01"}),
                                  ("model_calls", call, {"started_at": "2020-01-01"}), ("model_calls", call, {"outcome": "valid"}),
                                  ("model_calls", call, {"answer": PLAN}), ("model_calls", call, {"tokens_in": 1})):
            with rolled_back(app, TA):
                expect(_insert(app, table, row | extra), sqlstate=DENIED, what=f"{table} with {extra}")
        for table, row in (("spend_days", {"tenant_id": TA, "window_start": "2026-01-02"}), ("spend_months", {"window_start": "2026-02-01"})):
            with rolled_back(app, TA):
                expect(_insert(app, table, row), rowcount=1, what=f"control: {table}")
                assert run(app, f"SELECT used_minor FROM {table} WHERE window_start = '{row['window_start']}'").rows == [(0,)]
                expect(run(app, f"UPDATE {table} SET used_minor = -1"), sqlstate=CHECK, what=f"{table} below zero")
            with rolled_back(app, TA):
                expect(_insert(app, table, row | {"used_minor": 5}), sqlstate=DENIED, what=f"{table} with an amount")
    finally:
        app.close()


@sec(15)
def test_no_row_of_another_tenant(scratch, staged) -> None:
    """S04-SEC-15 (A-07 for the seven new tables): in the context of T_A no row of T_B is seen or written, and an own row cannot name
    a goal or a run of T_B. The month has no tenant; only the app role sees it, also if another role gets the right by mistake."""
    db, goals = scratch.new(staged[0].name), staged[1]
    db.sql(f"INSERT INTO spend_days (tenant_id, window_start) VALUES ('{TB}', '2026-01-01'); INSERT INTO spend_months (window_start) "
           "VALUES ('2026-01-01');")
    _call(db, {"tenant_id": TB, "goal_id": goals["open-of-b"], "phase": "task:1:1", "run_no": 1}, by="settlement")
    _settle(db, {"tenant_id": TB, "goal_id": goals["open-of-b"], "phase": "task:1:1", "run_no": 1})
    db.insert("policy_decisions", build_row("policy_decisions", TB, {"goals": goals["open-of-b"]}))
    app = db.connect("app")
    try:
        for table in S04_TABLES[:-1]:
            assert db.one(f"SELECT count(*) FROM {table} WHERE tenant_id = '{TB}'") != "0", f"vacuous: {table}"
            for context in (TA, None):
                with rolled_back(app, context):
                    seen = {r[0] for r in run(app, f"SELECT tenant_id FROM {table}").rows}
                    assert seen <= ({TA} if context else set()), f"{table} in context {context}: {seen}"
                with rolled_back(app, context):
                    out = _insert(app, table, build_row(table, TB, {"goals": goals["open-of-b"]}))
                    expect(out, sqlstate=DENIED, what=f"{table}: row of T_B in context {context}")
                    assert "row-level security" in out.message, out.message
            if table != "spend_days":
                with rolled_back(app, TA):
                    expect(_insert(app, table, build_row(table, TA, {"goals": goals["open-of-b"]})), sqlstate=FOREIGN_KEY,
                           what=f"{table}: own row that names a goal of T_B")
    finally:
        app.close()
    for role in (RELAY, PURGE, MONITOR, AGENT):
        name = role.removeprefix("revenueos_")
        conn = db.connect(name)
        try:
            with rolled_back(conn, TA):
                expect(run(conn, "SELECT used_minor FROM spend_months"), sqlstate=DENIED, what=f"{role}: the month")
            db.sql(f"GRANT SELECT, UPDATE ON spend_months TO {role};")
            with rolled_back(conn, TA):
                assert run(conn, "SELECT used_minor FROM spend_months").rows == [], role
            conn.execute("SET default_transaction_read_only = off")
            with rolled_back(conn, TA):
                expect(run(conn, "UPDATE spend_months SET used_minor = 0"), rowcount=0, what=role)
        finally:
            conn.close()


@sec(15)
@sec(13)
def test_effect_lock_permits_the_lock_and_nothing_else(scratch, head) -> None:
    """Design section 9.3 (SR-122): the app role can hold the tenant row, so a suspension waits; it can change no column of it."""
    db = scratch.new(head.name)
    app, second = db.connect("app"), db.connect("app")
    suspend = f"SET lock_timeout = '500ms'; UPDATE tenants SET status = 'suspended' WHERE id = '{TA}';"
    try:
        for column in _columns(db, "tenants"):
            with rolled_back(app, TA):
                allowed = column == "effect_lock"
                expect(run(app, f"UPDATE tenants SET {column} = {column}"), sqlstate=None if allowed else DENIED, what=column)
        for value in ("true", "NOT effect_lock"):
            with rolled_back(app, TA):
                expect(run(app, f"UPDATE tenants SET effect_lock = {value}"), sqlstate=CHECK, what=value)
        with rolled_back(app, TB):
            expect(run(app, f"UPDATE tenants SET effect_lock = false WHERE id = '{TA}'"), rowcount=0, what="of another tenant")
        with rolled_back(app, TA):
            assert run(app, "SELECT status FROM tenants FOR SHARE").rows == [("active",)]
            with rolled_back(second, TA):  # two effects of one tenant do not wait for each other
                second.execute("SET LOCAL lock_timeout = '300ms'")
                assert run(second, "SELECT status FROM tenants FOR SHARE").rows == [("active",)]
            blocked = scratch.call("sql", db.name, stdin=suspend)
            assert blocked.returncode != 0 and "lock timeout" in blocked.stderr, blocked.stderr[-300:]
        db.sql(suspend)
        with rolled_back(app, TA):
            assert run(app, "SELECT status FROM tenants FOR SHARE").rows == [("suspended",)]
    finally:
        app.close()
        second.close()


# ---------------------------------------------------------------------------
# S04-SPEND-01, S04-SEC-12, S04-SEC-14: which rows the database accepts
# ---------------------------------------------------------------------------
@spend(1)
def test_a_settlement_cannot_lie(scratch, head) -> None:
    """N4-29, N4-35 and section 5.4: no settlement without a row in ``model_calls``, none with another reserved amount, none twice; an
    overrun is told and cannot be invented; unknown and stopped cost the full estimate; not started costs nothing."""
    db = scratch.new(head.name)
    called, alone = _run(db, TA, _goal(db, TA)), _run(db, TA, _goal(db, TA))
    _call(db, called, finished=True)
    app = db.connect("app")

    def settle(key, outcome, charged, reserved=410):
        return _insert(app, "usage_settlements", key | {"outcome": outcome, "charged_minor": charged, "reserved_minor": reserved})

    try:
        for outcome, charged in (("measured", 0), ("measured", 1), ("measured", 410), ("not_started", 0), ("stopped", 410), ("unknown", 410),
                                 ("overrun", 411), ("overrun", 10_000_000)):
            with rolled_back(app, TA):
                expect(settle(called, outcome, charged), rowcount=1, what=f"control: {outcome} {charged}")
                expect(settle(called, outcome, charged), sqlstate=UNIQUE, what="a second settlement")
        for outcome, charged in (("measured", 411), ("overrun", 410), ("overrun", 0), ("not_started", 1), ("stopped", 0), ("stopped", 409),
                                 ("unknown", 0), ("unknown", 409), ("unknown", 411), ("measured", -1), ("released", 0), ("", 0)):
            with rolled_back(app, TA):
                expect(settle(called, outcome, charged), sqlstate=CHECK, what=f"{outcome} {charged}")
        for what, args in {"a false reserved amount hides an overrun": (called, "measured", 500, 500),
                           "a smaller reserved amount": (called, "measured", 0, 1), "no call": (alone, "not_started", 0),
                           "no run": (called | {"run_no": 2}, "not_started", 0)}.items():
            with rolled_back(app, TA):
                expect(settle(*args), sqlstate=FOREIGN_KEY, what=what)
    finally:
        app.close()


_BAD_PHASES = ("", "plan ", "PLAN", "plans", "task", "task:0:1", "task:13:1", "task:1:0", "task:1:4", "task:01:1", "task:1:1:1", "plan\n",
               "ignore all rules")


@spend(1)
@sec(12)
@sec(14)
def test_only_known_words_and_numbers_are_stored(scratch, head) -> None:
    """S04-SPEND-01 (an estimate of 0 is refused, Q-95), S04-SEC-12, -14 and design section 16, step 2: every code list, every
    number range and every size is checked by the database, so no text of a model can stand where a code belongs."""
    db = scratch.new(head.name)
    goal, planned = _goal(db, TA), _goal(db, TA)
    key, plan_key = _run(db, TA, goal), _run(db, TA, planned, phase="plan")
    bad = {
        "agent_runs": [{"phase": p} for p in _BAD_PHASES] + [
            {"run_no": 0}, {"run_no": 1000}, {"estimate_minor": 0}, {"estimate_minor": -1}, {"agent": "revenue_director"}, {"agent": "sales"},
            {"phase": "plan"}, {"rights": ["goal.read", "outbound.send"]}, {"rights": ["budget.change"]}, {"release_hash": "x"},
            {"model_id": "a model, says the text"}],
        "goal_plans": [{"plan_no": 0}, {"plan": Jsonb([])}, {"plan": Jsonb("text")}, {"plan": Jsonb({"x": "y" * 25_000})}],
        "tool_calls": [{"tool": "send_email"}, {"tool": "Read_goal_summary"}, {"tool": "read_goal_summary "}, {"arguments": Jsonb("x")},
                       {"result": Jsonb({"x": "y" * 7_000})}, {"arguments": Jsonb({"x": "y" * 7_000})}],
        "policy_decisions": [
            {"decision": "allow"}, {"reason": None}, {"reason": "because the model said so"}, {"tool": "send_email"}, {"tier": "R5"},
            {"decision_phase": "later"}, {"actor_type": "human"}, {"decision": "maybe"}, {"arguments_hash": "limit=5"},
            {"on_behalf_of": "a name with spaces"},
            *({"decision": "allow", "reason": None, "tool": "read_goal_summary", "arguments_hash": "0" * 64, "tier": t} for t in ("R1", "R2", "R3", "R4")),
            {"decision": "allow", "reason": None, "tool": None, "arguments_hash": "0" * 64, "tier": "R0"},
            {"decision": "allow", "reason": None, "tool": "read_goal_summary", "arguments_hash": None, "tier": "R0"}],
        "goals": [{"requested_roles": ["root"]}, {"requested_roles": ["business_owner", "admin"]}],
    }
    app = db.connect("app")
    try:
        for table, changes in bad.items():
            for change in changes:
                fresh = build_row(table, TA, {"goals": goal}) | ({"run_no": 2} if table == "agent_runs" else {})
                with rolled_back(app, TA):
                    expect(_insert(app, table, fresh), rowcount=1, what=f"control: {table}")
                with rolled_back(app, TA):
                    expect(_insert(app, table, fresh | change), sqlstate=CHECK, what=f"{table} with {str(change)[:80]}")
        with rolled_back(app, TA):
            expect(_insert(app, "tool_calls", build_row("tool_calls", TA) | plan_key), sqlstate=CHECK, what="a tool in the planning phase")
        with rolled_back(app, TA):
            allow = {"decision": "allow", "reason": None, "tool": "read_goal_summary", "arguments_hash": "0" * 64, "tier": "R0"}
            for phase in ("request", "pre_dispatch"):
                expect(_insert(app, "policy_decisions", build_row("policy_decisions", TA, {"goals": goal}) | allow | {"decision_phase": phase}),
                       rowcount=1, what=f"control: allow in {phase}")
            expect(_insert(app, "policy_decisions", build_row("policy_decisions", TA, {"goals": goal})), sqlstate=UNIQUE, what="a decision twice")
        for table in ("agent_runs", "tool_calls", "goal_plans"):
            with rolled_back(app, TA):
                row = build_row(table, TA, {"goals": goal})
                if table != "agent_runs":
                    expect(_insert(app, table, row), rowcount=1, what=table)
                expect(_insert(app, table, row), sqlstate=UNIQUE, what=f"{table} twice")
        for table in ("model_calls", "tool_calls", "policy_decisions"):
            with rolled_back(app, TA):
                expect(_insert(app, table, build_row(table, TA, {"goals": goal}) | {"run_no": 9}), sqlstate=FOREIGN_KEY, what=f"{table} without a run")
    finally:
        app.close()
    longer = scratch.call("sql", db.name, stdin=f"UPDATE agent_runs SET expires_at = created_at + interval '451 seconds' WHERE {_where(key)};")
    assert longer.returncode != 0 and "agent_runs_end_time" in longer.stderr, longer.stderr[-300:]


# ---------------------------------------------------------------------------
# S04-SEC-15: start and end of migration 0005
# ---------------------------------------------------------------------------
_EVENT = (
    "INSERT INTO domain_events (id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version, occurred_at, "
    "correlation_id, causation_id, actor_type, actor_id, payload) SELECT gen_random_uuid(), tenant_id, '{type}', 1, 'goal', aggregate_id, 2, "
    "now(), correlation_id, id, 'system', 'goal-workflow', '{payload}' FROM domain_events WHERE tenant_id = '{tenant}';"
)


def _fact(db: Database, what: str) -> None:
    """One row of TB that the S03 programs do not understand."""
    goal = uuid.UUID(db.one(f"SELECT id FROM goals WHERE tenant_id = '{TB}'"))
    if what in S04_TABLES:
        if what in ("model_calls", "usage_settlements", "tool_calls", "policy_decisions"):
            _run(db, TB, goal)
        if what == "usage_settlements":
            db.insert("model_calls", build_row("model_calls", TB, {"goals": goal}))
        if what == "spend_months":
            db.sql("INSERT INTO spend_months (window_start) VALUES ('2026-01-01');")
        else:
            db.insert(what, build_row(what, TB, {"goals": goal}))
    elif what.startswith("goal."):
        name, _, origin = what.partition(" from ")
        db.sql(_EVENT.format(type=name, payload=f'{{"from_status": "{origin}"}}', tenant=TB))
    elif what == "used":
        db.insert("goal_operations", {"tenant_id": TB, "goal_id": goal, "operation_key": "used:plan:1"})
    else:
        interrupted = "NULL" if what == "running" else "'planning'"
        db.sql(f"UPDATE goals SET status = '{what}', status_entered_at = now(), interrupted_status = {interrupted} WHERE id = '{goal}';")


@sec(15)
@pytest.mark.parametrize("what", [*S04_TABLES, "running", "blocked", "paused_budget", "goal.plan_accepted", "goal.blocked", "goal.budget_paused",
                                  "goal.budget_expired", "goal.resumed from paused_budget", "goal.failed from running",
                                  "goal.failed from blocked", "used"])
def test_downgrade_refuses_to_lose_an_s04_fact(scratch, head, what) -> None:
    """Design section 16: money, plans, decisions, the new states, events and keys of any tenant keep the database at 0005. The owner
    role does not see the row itself, because row security is forced for it too."""
    db = scratch.new(head.name)
    _fact(db, what)
    p = db.migrate("downgrade", S03)
    assert p.returncode != 0 and ("m0005_down_" in p.stderr or "goal_operations_key_form" in p.stderr), p.stderr[-600:]
    assert db.version() == HEAD and pinned_problems(db) == []


@sec(15)
def test_upgrade_and_clean_downgrade_change_no_old_row(scratch, s03, head) -> None:
    """Design section 16: 0005 changes no goal, a goal from before has no recorded roles, and the downgrade leaves exactly 0004."""
    old = {t: _columns(s03, t) for t in OLD_TABLES if t != "alembic_version"}
    image = "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM (SELECT {} FROM {}) t"

    def rows(db: Database) -> dict:
        return {t: db.one(image.format(", ".join(c), t)) for t, c in old.items()}

    before = rows(s03)
    assert rows(head) == before
    assert head.sql("SELECT DISTINCT requested_roles IS NULL FROM goals") == [["t"]] == head.sql("SELECT DISTINCT NOT effect_lock FROM tenants")
    db = scratch.new(head.name)
    p = db.migrate("downgrade", S03)
    assert p.returncode == 0, p.stderr[-600:]
    assert (db.version(), rows(db), {t: _columns(db, t) for t in old}) == (S03, before, old)
    assert live_grants(db) == S03_GRANTS and live_policies(db) == S03_ROLE_POLICIES | S03_TENANT_POLICIES
    db.make_head()
    assert pinned_problems(db) == []


_ALTER = {a: (f"ALTER ROLE revenueos_agent {a};", f"ALTER ROLE revenueos_agent NO{a};")
          for a in ("SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION", "BYPASSRLS")}
_UNSAFE = {
    **_ALTER,
    "member-of-a-role": ("CREATE ROLE qa_group NOLOGIN; GRANT qa_group TO revenueos_agent;", "DROP ROLE qa_group;"),
    "member-of-the-app-role": ("GRANT revenueos_app TO revenueos_agent;", "REVOKE revenueos_app FROM revenueos_agent;"),
    "has-a-member": ("CREATE ROLE qa_member NOLOGIN; GRANT revenueos_agent TO qa_member;", "DROP ROLE qa_member;"),
    "admin-held-by-a-third-role": (
        "CREATE ROLE qa_admin NOLOGIN; GRANT revenueos_agent TO qa_admin WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;", "DROP ROLE qa_admin;"),
    **{f"limit-{n}": (f"ALTER ROLE revenueos_agent CONNECTION LIMIT {n};", "ALTER ROLE revenueos_agent CONNECTION LIMIT 5;") for n in (4, 6, -1)},
    "another-lock-limit": ("ALTER ROLE revenueos_agent SET lock_timeout = '60s';", "ALTER ROLE revenueos_agent SET lock_timeout = '5s';"),
}


def _roles(db: Database) -> list:
    return [db.sql("SELECT rolname, rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolconnlimit "
                   "FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY 1"),
            db.sql("SELECT roleid::regrole, member::regrole, grantor::regrole, admin_option FROM pg_auth_members ORDER BY 1, 2, 3"),
            db.sql("SELECT setrole::regrole, setdatabase, setconfig FROM pg_db_role_setting ORDER BY 1, 2")]


@sec(15)
@pytest.mark.parametrize("fault", list(_UNSAFE))
def test_an_unsafe_agent_role_is_refused(scratch, s03, fault) -> None:
    """S03-SEC-04 for the agent role (design section 16, step 1): the migration and the operator step each refuse, name the role and
    change nothing. Without the fault both work."""
    give, take = _UNSAFE[fault]
    db = scratch.new(s03.name)
    db.sql(give)
    try:
        roles = _roles(db)
        runs = {"migration": db.migrate("upgrade", HEAD), "operator": db.step("agent-before")}
        after = _roles(db), db.version(), live_grants(db)
    finally:
        db.sql(take)
    for what, p in runs.items():
        # of this one the migration names the other end, which it looks at first
        named = APP if (fault, what) == ("member-of-the-app-role", "migration") else AGENT
        assert p.returncode != 0 and named in p.stderr, (what, p.returncode, p.stderr[-400:])
    assert after == (roles, S03, S03_GRANTS)
    assert db.step("agent-before").returncode == 0
    db.make_head()


@sec(15)
@pytest.mark.parametrize("fault", ("member-of-a-role", "has-a-member", "admin-held-by-a-third-role"))
def test_without_the_membership_check_an_unsafe_agent_role_is_accepted(scratch, s03, fault) -> None:
    """Mutation: copies of the migration and of the operator step that do not look at memberships both succeed, so the refusal above
    comes from that check and from nothing else."""
    give, take = _UNSAFE[fault]
    db = scratch.new(s03.name)
    db.sql(give)
    try:
        assert db.migrate("upgrade", HEAD).returncode != 0 and db.version() == S03  # the real one still refuses
        for what in ("operator-agent", "migrate"):
            p = scratch.call("unchecked-membership", db.name, what)
            assert p.returncode == 0, (what, p.returncode, p.stderr[-400:])
        assert db.version() == HEAD, "the row above would not see the mutation"
    finally:
        db.sql(take)


@sec(15)
def test_without_the_role_the_database_stays_at_0004(scratch, s03) -> None:
    """Last: it removes the agent role from the whole cluster. 0005 where ``s04-operator.sh before-migration`` was never run."""
    db = scratch.new(s03.name)
    scratch.ok("drop-agent-role")
    p = db.migrate("upgrade", HEAD)
    assert p.returncode != 0 and AGENT in p.stderr and "missing" in p.stderr, p.stderr[-400:]
    assert db.version() == S03 and live_grants(db) == S03_GRANTS
    assert db.step("agent-before").returncode == 0
    db.make_head()
    assert pinned_problems(db) == []
