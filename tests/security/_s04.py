"""One database with the S04 tables, and the S04 activities asked one by one, without Temporal (QA-owned).

The names used here are those that the design fixes (S04_PLANNER_DESIGN.md sections 2, 12, 14 and 18): the activities with their
input and answer, tables, roles and event types. An activity that the product does not have yet is reported as BLOCKED, with its
name and work package, and the test fails: it is never skipped (S04 list, section 7 rule 1).

Expectations are not taken from the product: caps, estimate and limits are the numbers of S04-ratified and of the design, and the
windows are calculated by PostgreSQL. Set-up and moves of stored times are operator SQL (design section 17.3); evidence is read by the
inspector. The app string and the agent string of a scratch database are both here, as the monitor's is in the S03 tests: no process
of the product gets two strings, and no string of the gate's own database is used.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import os
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import OperationalError, sql
from psycopg.types.json import Jsonb

from revenueos_testlib import report_blocked, valid_goal_body

from ._rows import build_row, new_marker
from ._s02 import RUN_KEY
from ._scratch import TA, Database
from ._temporal import workflow_id

ESTIMATE = 410
GOAL_CAP, DAY_CAP, MONTH_CAP = 50_000, 200_000, 2_500_000  # paise, D-64
CALL_LIMIT, RUN_LIMIT = 150, 450  # seconds
PACKAGE = {"reserve_run": "A8", "settle_run": "A8", "use_run": "A8", "run_tool": "A8", "expire_budget_pause": "A8", "call_model": "A6"}
DAY = "date_trunc('day', {} AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'"
MONTH = "date_trunc('month', {} AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'"
# the events that bring a goal to a state, one per version
_WAY = {
    "accepted": ("goal.created",), "planning": ("goal.created", "goal.planning_started"),
    "running": ("goal.created", "goal.planning_started", "goal.plan_accepted"),
}


def blocked(what: str, package: str) -> None:
    report_blocked(f"{what} does not exist yet (work package {package})")


def insert_text(rows: Iterable[tuple[str, dict]]) -> str:
    """One operator script for many rows: each ``docker exec`` costs more than fifty inserts."""
    out = []
    for table, row in rows:
        values = ", ".join(sql.Literal(v).as_string(None) for v in row.values())
        out.append(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({values});")
    return "\n".join(out)


class Ledger:
    """A database at the newest schema with the active tenants TA and TB, an app engine and an inspector."""

    def __init__(self, db: Database, *, pool: int = 5) -> None:
        from revenueos_persistence import create_app_engine

        self.db = db
        db.scratch.ok("inspector", db.name)
        self.inspector = db.connect("inspector")
        self._engines = [create_app_engine(self.dsn("app"), application_name="qa-s04", pool_size=pool)]
        self.app = self._engines[0]
        self._activities: dict[str, Callable] | None = None
        self.base = {"day": {}, "month": 0}  # used before the test began, not in ``agent_runs``
        while int(self.one(f"SELECT extract(epoch FROM {DAY.format('now()')} + interval '1 day' - now())")) < 240:
            time.sleep(5)  # no test of this file straddles midnight in Kolkata unless it says so

    def close(self) -> None:
        self.inspector.close()
        for engine in self._engines:
            engine.dispose()

    def dsn(self, role: str) -> str:
        return self.db.scratch.ok("dsn", role, self.db.name).strip()

    # -- evidence ---------------------------------------------------------------------------------------
    def rows(self, statement: str, params: Any = None) -> list[tuple]:
        try:
            return self.inspector.execute(statement, params).fetchall()
        except OperationalError:  # the test has stopped the server since the last question
            self.inspector.close()
            self.inspector = self.db.connect("inspector")
            return self.inspector.execute(statement, params).fetchall()

    def one(self, statement: str, params: Any = None) -> Any:
        return self.rows(statement, params)[0][0]

    def runs(self, goal: uuid.UUID) -> list[tuple]:
        """(phase, run_no, claimed_by, call outcome, code, settlement, charged), oldest first."""
        return self.rows(
            "SELECT r.phase, r.run_no, c.claimed_by, c.outcome, c.refusal_code, s.outcome, s.charged_minor FROM agent_runs r "
            f"LEFT JOIN model_calls c USING ({', '.join(RUN_KEY)}) LEFT JOIN usage_settlements s USING ({', '.join(RUN_KEY)}) "
            "WHERE r.goal_id = %s ORDER BY r.created_at", (goal,))

    def plans(self, goal: uuid.UUID) -> int:
        return self.one("SELECT count(*) FROM goal_plans WHERE goal_id = %s", (goal,))

    def decisions(self, goal: uuid.UUID) -> list[tuple]:
        return self.rows("SELECT phase, run_no, decision_phase, decision, reason FROM policy_decisions WHERE goal_id = %s ORDER BY created_at", (goal,))

    def state(self, goal: uuid.UUID) -> tuple:
        return self.rows("SELECT status, row_version, interrupted_status FROM goals WHERE id = %s", (goal,))[0]

    def last_event(self, goal: uuid.UUID) -> tuple:
        """(type, version, from, to, reason, actor type); the same row must wait in the outbox."""
        row = self.rows(
            "SELECT event_type, aggregate_version, payload ->> 'from_status', payload ->> 'to_status', payload ->> 'reason_code', actor_type, id "
            "FROM domain_events WHERE aggregate_id = %s ORDER BY aggregate_version DESC LIMIT 1", (goal,))[0]
        assert self.one("SELECT count(*) FROM outbox_events WHERE id = %s", (row[-1],)) == 1, "the event is not in the outbox"
        return row[:-1]

    def image(self) -> dict[str, str]:
        """NOEFFECT over every table but the clock's."""
        names = [t for (t,) in self.rows("SELECT tablename::text FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")]
        return {t: self.one(f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {t} t") for t in names}

    @contextmanager
    def no_effect(self) -> Iterator[None]:
        before = self.image()
        yield
        after = self.image()
        assert after == before, f"changed: {[t for t in after if after[t] != before[t]]}"

    def used(self, tenant: uuid.UUID = TA) -> tuple[int, int]:
        """What the two counters say for the windows of now."""
        return (
            self.one(f"SELECT coalesce(sum(used_minor), 0)::bigint FROM spend_days WHERE tenant_id = %s AND window_start = {DAY.format('now()')}",
                     (tenant,)),
            self.one(f"SELECT coalesce(sum(used_minor), 0)::bigint FROM spend_months WHERE window_start = {MONTH.format('now()')}"),
        )

    def books(self) -> None:
        """The counters equal the ledger: per window of the RESERVATION, the charge of a settled run and the estimate of another."""
        ledger = ("(SELECT r.*, coalesce(s.charged_minor, r.estimate_minor) AS cost FROM agent_runs r LEFT JOIN usage_settlements s "
                  f"USING ({', '.join(RUN_KEY)})) x")
        days = {(t, w): int(c) for t, w, c in self.rows(f"SELECT tenant_id, day_start, sum(cost) FROM {ledger} GROUP BY 1, 2")}
        for key, amount in self.base["day"].items():
            days[key] = days.get(key, 0) + amount
        got = {(t, w): u for t, w, u in self.rows("SELECT tenant_id, window_start, used_minor FROM spend_days")}
        assert {k: v for k, v in got.items() if v} == {k: v for k, v in days.items() if v}, "day counters differ from the ledger"
        month = int(self.one(f"SELECT coalesce(sum(cost), 0) FROM {ledger}")) + self.base["month"]
        assert int(self.one("SELECT coalesce(sum(used_minor), 0) FROM spend_months")) == month, "month counter differs from the ledger"

    # -- set-up -------------------------------------------------------------------------------------------
    def leave(self, *, day: int | None = None, month: int | None = None, tenant: uuid.UUID = TA) -> None:
        """Set the counters of now so that exactly this much is left."""
        for value, cap, what in ((day, DAY_CAP, "day"), (month, MONTH_CAP, "month")):
            if value is None:
                continue
            used = cap - value
            start = self.one(f"SELECT {(DAY if what == 'day' else MONTH).format('now()')}")
            before = self.used(tenant)[0 if what == "day" else 1]
            if what == "day":
                self.db.sql(f"INSERT INTO spend_days VALUES ('{tenant}', '{start}', {used}) ON CONFLICT (tenant_id, window_start) "
                            f"DO UPDATE SET used_minor = {used};")
                self.base["day"][tenant, start] = self.base["day"].get((tenant, start), 0) + used - before
            else:
                self.db.sql(f"INSERT INTO spend_months VALUES ('{start}', {used}) ON CONFLICT (window_start) DO UPDATE SET used_minor = {used};")
                self.base["month"] += used - before

    def next_day(self) -> None:
        """Midnight in Kolkata has passed: every reservation and both counters are of the day before now, on the first of a month also of the
        month before. The clock of the server can't be moved, so the windows are."""
        before = MONTH.format("(now() - interval '1 day')")
        self.db.sql(
            f"BEGIN; UPDATE spend_months SET window_start = {before} WHERE window_start = {MONTH.format('now()')} AND window_start <> {before}; "
            f"UPDATE agent_runs SET day_start = day_start - interval '1 day', month_start = {MONTH.format("(day_start - interval '1 day')")}; "
            "UPDATE spend_days SET window_start = window_start - interval '1 day'; COMMIT;")
        self.base["day"] = {(tenant, start - timedelta(days=1)): used for (tenant, start), used in self.base["day"].items()}

    def goals(self, *tenants: uuid.UUID, status: str = "planning", limit: int = GOAL_CAP, text: str | None = None, **changes) -> list[uuid.UUID]:
        """Goals as the API writes them, brought to ``status`` with one event per version."""
        script, made = [], []
        for tenant in tenants:
            body = valid_goal_body(new_marker())
            body["execution"]["max_model_spend_minor"] = limit
            goal = build_row("goals", tenant) | {
                "original_intent": text or body.pop("intent"), "goal_spec": Jsonb({k: v for k, v in body.items() if k != "intent"}),
                "max_model_spend_minor": limit, "row_version": len(_WAY[status]), "status": status, "status_entered_at": datetime.now(UTC),
            } | changes
            script.append(("goals", goal))
            cause = None
            for version, event in enumerate(_WAY[status], 1):
                row = build_row("domain_events", tenant, {"goals": goal["id"]}) | {"event_type": event, "aggregate_version": version}
                row |= {"causation_id": cause}
                cause = row["id"]
                script += [("domain_events", row), ("outbox_events", row)]
            made.append(goal["id"])
        self.db.sql(insert_text(script))
        return made

    def goal(self, tenant: uuid.UUID = TA, **changes) -> uuid.UUID:
        return self.goals(tenant, **changes)[0]

    def set_goal(self, goal: uuid.UUID, **columns: Any) -> None:
        sets = ", ".join(f"{c} = {sql.Literal(v).as_string(None)}" for c, v in columns.items())
        self.db.sql(f"UPDATE goals SET {sets} WHERE id = '{goal}';")

    def by_a_person(self, goal: uuid.UUID, event: str, status: str, before: str | None, tenant: uuid.UUID = TA) -> None:
        """What a committed command leaves: the state, the next version and its event."""
        version = self.state(goal)[1] + 1
        row = build_row("domain_events", tenant, {"goals": goal}) | {"event_type": event, "aggregate_version": version, "causation_id": self.one(
            "SELECT id FROM domain_events WHERE aggregate_id = %s ORDER BY aggregate_version DESC LIMIT 1", (goal,))}
        old = sql.Literal(before).as_string(None)
        self.db.sql(f"BEGIN; UPDATE goals SET status = '{status}', interrupted_status = {old}, row_version = {version}, status_entered_at = now() "
                    f"WHERE id = '{goal}'; {insert_text([('domain_events', row), ('outbox_events', row)])} COMMIT;")

    def pause(self, goal: uuid.UUID) -> None:
        self.by_a_person(goal, "goal.paused", "paused", self.state(goal)[0])

    def resume(self, goal: uuid.UUID) -> None:
        self.by_a_person(goal, "goal.resumed", self.state(goal)[2], None)

    def quarantine(self, goal: uuid.UUID) -> None:
        self.db.sql("UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected' WHERE id = (SELECT id FROM outbox_events "
                    f"WHERE aggregate_id = '{goal}' ORDER BY aggregate_version DESC LIMIT 1);")

    def reprice(self, goal: uuid.UUID, amount: int) -> None:
        """The only run of the goal was reserved for this amount, in both counters of today."""
        self.db.sql(
            f"UPDATE spend_days d SET used_minor = used_minor + {amount} - r.estimate_minor FROM agent_runs r WHERE r.goal_id = '{goal}' "
            "AND d.tenant_id = r.tenant_id AND d.window_start = r.day_start; "
            f"UPDATE spend_months m SET used_minor = used_minor + {amount} - r.estimate_minor FROM agent_runs r WHERE r.goal_id = '{goal}' "
            f"AND m.window_start = r.month_start; UPDATE agent_runs SET estimate_minor = {amount} WHERE goal_id = '{goal}';")

    def move(self, goal: uuid.UUID, seconds: int) -> None:
        """Every run and call of the goal happened this much earlier, and so did the change to its state. The windows of the reservation stay."""
        self.db.sql(
            f"UPDATE goals SET status_entered_at = status_entered_at - interval '{seconds} seconds' WHERE id = '{goal}'; "
            f"UPDATE agent_runs SET created_at = created_at - interval '{seconds} seconds', expires_at = expires_at - interval '{seconds} seconds' "
            f"WHERE goal_id = '{goal}'; UPDATE model_calls SET started_at = started_at - interval '{seconds} seconds', "
            f"finished_at = finished_at - interval '{seconds} seconds' WHERE goal_id = '{goal}';")

    # -- the agent's part of a call, without the product ------------------------------------------------------
    def claim(self, goal: uuid.UUID, phase: str, run_no: int, tenant: uuid.UUID = TA) -> dict:
        key = {"tenant_id": tenant, "goal_id": goal, "phase": phase, "run_no": run_no}
        self.db.insert("model_calls", key | {"claimed_by": "agent"})
        return key

    def finish(self, key: dict, outcome: str = "valid", *, code: str | None = None, answer: dict | None = None, tokens: tuple = (100, 100)) -> None:
        values = {"finished_at": "clock_timestamp()", "outcome": f"'{outcome}'"}
        if code:
            values["refusal_code"] = f"'{code}'"
        if answer is not None:
            values["answer"] = sql.Literal(Jsonb(answer)).as_string(None)
        for column, count in zip(("tokens_in", "tokens_out"), tokens, strict=True):
            if count is not None:
                values[column] = str(count)
        where = " AND ".join(f"{k} = '{v}'" for k, v in key.items())
        self.db.sql(f"UPDATE model_calls SET {', '.join(f'{c} = {v}' for c, v in values.items())} WHERE {where};")

    # -- the product's activities ---------------------------------------------------------------------------
    def activity(self, name: str) -> Callable:
        if self._activities is None:
            from temporalio import activity

            from revenueos_agents import prompt_hashes
            from revenueos_orchestrator.activities import GoalActivities
            from revenueos_policy import load_release

            class NoFaults:
                def at(self, point: str, subject: uuid.UUID | None = None) -> None:
                    pass

            release = load_release()
            release.check_prompts(prompt_hashes())
            found = GoalActivities(self.app, NoFaults(), release=release, tz=os.environ.get("REVENUEOS_SPEND_WINDOW_TZ", "Asia/Kolkata")).all()
            self._activities = {activity._Definition.must_from_callable(f).name: f for f in found}
        if name not in self._activities:
            blocked(f"the activity {name!r}", PACKAGE[name])
        return self._activities[name]

    def ask(self, name: str, goal: uuid.UUID, *, tenant: uuid.UUID = TA, under: str | None = None, call: Callable | None = None, **more) -> dict | str:
        """The answer without its empty fields, or the type of the error. ``under`` is the ID of the asking workflow."""
        from temporalio.exceptions import ApplicationError
        from temporalio.testing import ActivityEnvironment

        call = call or self.activity(name)
        environment = ActivityEnvironment()
        environment.info = dataclasses.replace(environment.info, workflow_id=under or workflow_id(tenant, goal), activity_type=name)
        kind = next(iter(inspect.signature(call, eval_str=True).parameters.values())).annotation
        argument = kind.model_validate({"tenant_id": tenant, "goal_id": goal} | more)
        try:
            if inspect.iscoroutinefunction(call):
                answer = asyncio.run(_run_async(environment, call, argument))
            else:
                answer = environment.run(call, argument)
        except ApplicationError as exc:
            return exc.type or type(exc).__name__
        return {k: v for k, v in answer.model_dump(mode="json").items() if v is not None}

    def reserve(self, goal: uuid.UUID, phase: str = "plan", run_no: int = 1, tenant: uuid.UUID = TA) -> dict:
        """A reservation that must work. Returns its key."""
        assert self.ask("reserve_run", goal, tenant=tenant) == {"outcome": "reserved", "phase": phase, "run_no": run_no}
        return {"tenant_id": tenant, "goal_id": goal, "phase": phase, "run_no": run_no}

    def answered(self, goal: uuid.UUID, answer: dict, phase: str = "plan", run_no: int = 1, tenant: uuid.UUID = TA) -> dict:
        """Reserve, claim, store the answer as ``valid`` whatever it says, settle. Returns the key of the run."""
        key = self.reserve(goal, phase, run_no, tenant)
        self.claim(goal, phase, run_no, tenant)
        self.finish(key, "valid", answer=answer)
        assert self.ask("settle_run", goal, tenant=tenant) == {"outcome": "measured"}
        return key


async def _run_async(environment: Any, call: Callable, argument: Any) -> Any:
    return await environment.run(call, argument)


def other_sessions(watcher) -> list[tuple[str, float]]:
    """(state, seconds since its transaction began) of every other session of the watcher's own role in its database. The server shows
    a role the state of its own sessions, so nobody needs the superuser for it (D-20); from the inspector the state is hidden."""
    return watcher.execute(
        "SELECT state, coalesce(extract(epoch FROM clock_timestamp() - xact_start), 0)::float FROM pg_stat_activity "
        "WHERE usename = current_user AND datname = current_database() AND pid <> pg_backend_pid()").fetchall()


def days_ago(days: float, seconds: float = 0) -> datetime:
    return datetime.now(UTC) - timedelta(days=days, seconds=seconds)
