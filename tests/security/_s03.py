"""The real S03 processes on a database and a Temporal server of their own (QA-owned; S03_SECURITY_TEST_LIST.md section 3).

``Stage`` adds the two workers and the monitor to the ``Bench`` of S02. Written from S03_WORKFLOW_DESIGN.md sections 3 to 9
and 12; imports no implementation code. Every run of a process checks its own output (``Run``): keys of the allowlist only, no
password, connection string, token or marker. ``Stage.close`` does the same for the processes that were still running, and
scans every Temporal history that the test made (HISTSCAN), so these two checks belong to every test that uses a stage.
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import sys
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ._relay import APP_DSN_ENV, CONSUMER, MARKER, RELAY_ENV, TEMPORAL_ENV, Bench, Process, Run
from ._rows import build_row
from ._s02 import Cast, create_goal
from ._scratch import TA, Scratch
from ._temporal import Temporal, history_problems, until, workflow_id

MONITOR_DSN_ENV = "REVENUEOS_MONITOR_DATABASE_URL"
RELAY, WORKFLOW, ACTIVITY, MONITOR = "relay", "workflow-worker", "activity-worker", "monitor"
COMMANDS = {RELAY: "REVENUEOS_RELAY_RUN_CMD", WORKFLOW: "REVENUEOS_WORKFLOW_WORKER_RUN_CMD",
            ACTIVITY: "REVENUEOS_ACTIVITY_WORKER_RUN_CMD", MONITOR: "REVENUEOS_MONITOR_RUN_CMD"}
S03_ENV = tuple(dict.fromkeys((*RELAY_ENV, *COMMANDS.values())))
# Which strings a process holds (design section 9). Every S03 process also gets the Temporal address.
STRINGS = {RELAY: ("relay", "app"), WORKFLOW: (), ACTIVITY: ("app",), MONITOR: ("monitor",)}
DSN_ENV = {"relay": "REVENUEOS_RELAY_DATABASE_URL", "app": APP_DSN_ENV, "monitor": MONITOR_DSN_ENV,
           "purge": "REVENUEOS_PURGE_DATABASE_URL"}
FAULT, SUBJECT = "REVENUEOS_FAULT_INJECT", "REVENUEOS_FAULT_EVENT_ID"
READ_INTERVAL, PARK = "REVENUEOS_WORKFLOW_TEST_READ_INTERVAL_MS", "REVENUEOS_WORKFLOW_TEST_PARK_MS"
REFUSAL_WAIT, MONITOR_LIMIT = "REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS", "REVENUEOS_MONITOR_TEST_LIMIT_MS"
CLEAN, FINDINGS, UNCHECKED = 0, 4, 1  # exit codes of ``revenueos-monitor --once`` (design section 8)
OPEN = ("accepted", "planning", "paused", "running", "paused_budget", "blocked")  # the last three since S04
# What the work on a goal leaves with the default script of the mock, after ``planning:<version>``: the plan, and each answer that ended
# something. The two answers between them ask for a tool, and their record is in ``tool_calls``. (The three steps of S03 are gone.)
USED = ("used:plan:1", "used:task:1:2:1", "used:task:2:2:1")
TC = uuid.UUID("5ec02000-0000-4000-8000-00000000000d")  # a third active tenant
_OPEN_SQL = f"({', '.join(map(repr, OPEN))})"
# event of the workflow -> the first part of its operation key; ``goal.cancelled`` is one of them only after 7 days in ``paused_budget``
_KEYS = {"goal.planning_started": "planning", "goal.plan_accepted": "plan_accepted", "goal.blocked": "blocked",
         "goal.budget_paused": "budget_paused", "goal.failed": "failed"}
_BY_SYSTEM = f"d.event_type IN ({', '.join(map(repr, _KEYS))}) OR (d.event_type = 'goal.cancelled' AND d.actor_type = 'system')"
_KEY_OF_EVENT = f"CASE d.event_type {' '.join(f'WHEN {e!r} THEN {k!r}' for e, k in _KEYS.items())} ELSE 'budget_expired' END"

# Everything that a finished run may leave in the database (design sections 4.2 to 5). Each query names what is wrong.
_PROBLEMS = {
    "a goal's versions have a gap, or do not end at row_version": """
        SELECT g.id, g.row_version, string_agg(d.aggregate_version::text, ',' ORDER BY d.aggregate_version)
          FROM goals g LEFT JOIN domain_events d ON d.aggregate_id = g.id AND d.tenant_id = g.tenant_id
         GROUP BY g.id, g.row_version
        HAVING count(d.id) <> g.row_version OR max(d.aggregate_version) <> g.row_version OR min(d.aggregate_version) <> 1""",
    "ledger and outbox differ": """
        SELECT coalesce(d.id, o.id) FROM domain_events d FULL JOIN outbox_events o ON o.id = d.id
         WHERE d.id IS NULL OR o.id IS NULL""",
    "a transition without its key, or a key without its transition": f"""
        SELECT coalesce(k.goal_id, d.aggregate_id), k.operation_key, d.event_type, d.aggregate_version
          FROM (SELECT * FROM goal_operations WHERE operation_key !~ '^(step|used):') k
          FULL JOIN (SELECT * FROM domain_events d WHERE {_BY_SYSTEM}) d
            ON d.aggregate_id = k.goal_id AND d.tenant_id = k.tenant_id
           AND k.operation_key = {_KEY_OF_EVENT} || ':' || (d.aggregate_version - 1)
         WHERE k.goal_id IS NULL OR d.id IS NULL""",
    "a system event with wrong fields": f"""
        SELECT d.id, d.event_type, d.actor_type, d.actor_id FROM domain_events d
          LEFT JOIN domain_events b ON b.aggregate_id = d.aggregate_id AND b.tenant_id = d.tenant_id
           AND b.aggregate_version = d.aggregate_version - 1
         WHERE ({_BY_SYSTEM}) AND (d.actor_type <> 'system' OR d.actor_id <> 'goal-workflow'
            OR d.causation_id IS DISTINCT FROM b.id OR d.correlation_id IS DISTINCT FROM b.correlation_id
            OR d.occurred_at NOT BETWEEN b.occurred_at AND now())""",
    "a system actor outside the system events": f"""
        SELECT id, event_type FROM domain_events d WHERE (actor_type = 'system') <> ({_BY_SYSTEM})
            OR (actor_type = 'system' AND event_type = 'goal.cancelled' AND payload ->> 'from_status' <> 'paused_budget')""",
    "an audit row for a system transition": "SELECT id FROM audit_log WHERE actor_type = 'system' OR actor_id = 'goal-workflow'",
    "a state that no stage up to S04 writes": f"SELECT id, status FROM goals WHERE status NOT IN ('cancelled', 'failed') AND status NOT IN {_OPEN_SQL}",
    "an event into a state that no stage up to S04 writes": f"""
        SELECT id, payload ->> 'to_status' FROM domain_events
         WHERE payload ->> 'to_status' NOT IN ('cancelled', 'failed') AND payload ->> 'to_status' NOT IN {_OPEN_SQL}""",
    "a used answer without its paid call, or an answer of a task without a plan": """
        SELECT o.goal_id, o.operation_key FROM goal_operations o
          LEFT JOIN usage_settlements s ON (s.tenant_id, s.goal_id) = (o.tenant_id, o.goal_id) AND o.operation_key = 'used:' || s.phase || ':' || s.run_no
          LEFT JOIN goal_plans p ON (p.tenant_id, p.goal_id) = (o.tenant_id, o.goal_id)
         WHERE o.operation_key ~ '^used:' AND (s.outcome IS NULL OR s.outcome NOT IN ('measured', 'overrun')
            OR (o.operation_key ~ '^used:task:' AND p.goal_id IS NULL))""",
    # Only the workflow of S03 writes these keys: the goals that it had begun before the upgrade (test_s03_kill.py), and a request by hand.
    "a step out of order": """
        SELECT goal_id, string_agg(operation_key, ',' ORDER BY operation_key) FROM goal_operations WHERE operation_key ~ '^step:'
         GROUP BY goal_id HAVING max(right(operation_key, 1)::int) <> count(*)""",
    "a quarantined event": "SELECT id, quarantine_reason, last_error_code FROM outbox_events WHERE quarantined_at IS NOT NULL",
}


class Stage(Bench):
    """One database, the module's Temporal server, and the processes that this test starts."""

    def __init__(self, scratch: Scratch, template: str, temporal: Temporal) -> None:
        temporal.clean()
        super().__init__(scratch, template, temporal)
        self.dsn["monitor"] = scratch.ok("dsn", "monitor", self.db.name).strip()
        self.secrets += (self.dsn["monitor"].split("://", 1)[1].split("@", 1)[0].split(":", 1)[1],)
        self.running: list[tuple[str, Process]] = []
        self.runs: list[tuple[str, Run]] = []  # every finished process with its checked output
        self.since = temporal.now()
        self.own_forgery: set[str] = set()  # workflows whose content the test wrote and checks itself
        self._received_before_a_loss: set[str] = set()

    # -- processes ----------------------------------------------------------------------------------
    def start(self, name: str, *args: str, change: str | None = None, **extra: Any) -> Process:
        """``change`` (Python; ``m`` is the module of the process) makes a mutated copy of the command."""
        strings = {DSN_ENV[s]: self.dsn[s] for s in STRINGS[name]} | {TEMPORAL_ENV: self.temporal_address}
        if name == RELAY:
            strings["REVENUEOS_RELAY_POLL_INTERVAL_MS"] = "50"
        command = shlex.split(os.environ[COMMANDS[name]])
        if change is not None:
            module, main = ("cli", "relay_main") if name == RELAY else (name.replace("-", "_"), "main")
            command = [sys.executable, "-c", f"import sys, revenueos_workers.{module} as m\n{change}\nsys.exit(m.{main}(sys.argv[1:]))"]
        process = Process([*command, *args], self.environment(strings, extra), self.secrets)
        self.running.append((name, process))
        return process

    def fleet(self, *names: str, **extra: Any) -> None:
        """The processes that run all the time; ``extra`` goes to each of them."""
        for name in names or (RELAY, WORKFLOW, ACTIVITY):
            self.start(name, **extra)

    def once(self, name: str, *, rc: int | None = None, **extra: Any) -> Run:
        run = self.end(self.start(name, "--once", **extra))
        assert rc is None or run.rc == rc, (name, run.rc, run.stderr[-300:], [r for r in run.records if r["level"] != "INFO"][-5:])
        return run

    def end(self, process: Process, *, how: str = "wait") -> Run:
        """``wait`` for its own end, ``stop`` (SIGTERM) or ``kill`` (SIGKILL)."""
        name = next(n for n, p in self.running if p is process)
        self.running = [(n, p) for n, p in self.running if p is not process]
        if how == "kill":
            process.kill()
        run = process.stop() if how == "stop" else process.finish()
        self.runs.append((name, run))
        return run

    def end_all(self, *names: str, how: str = "kill") -> None:
        chosen = [p for n, p in self.running if not names or n in names]
        if how == "kill":  # all of them at once, not one after the other
            for p in chosen:
                if p.popen.poll() is None:
                    p.popen.kill()
        for p in chosen:
            self.end(p, how=how)

    def records(self, name: str) -> list[dict]:
        """Every log record so far of all processes of this kind, finished or not."""
        texts = [r.stdout for n, r in self.runs if n == name] + [p.read("out") for n, p in self.running if n == name]
        return [json.loads(line) for text in texts for line in text.splitlines(keepends=True) if line.endswith("\n")]

    def close(self) -> None:
        self.end_all()
        problems = self.histories_problems()
        assert problems == [], problems[:10]

    def _received(self) -> dict[str, str]:
        """Event -> workflow ID, for each receipt: the relay has told Temporal about these."""
        return {e: workflow_id(t, g) for e, t, g in self.db.sql(
            "SELECT DISTINCT i.event_id, d.tenant_id, d.aggregate_id FROM consumer_inbox i JOIN domain_events d ON d.id = i.event_id "
            f"WHERE i.consumer = '{CONSUMER}'")}

    def lose_everything(self) -> None:
        """W4b. The histories are scanned first: afterwards nobody can."""
        assert (problems := self.histories_problems()) == [], problems[:10]
        self.since = self.temporal.now()
        self.temporal.lose_everything()
        self._received_before_a_loss = set(self._received())  # these goals may have no history now

    def histories_problems(self) -> list[str]:
        """HISTSCAN over every run that this test made. The host name must be nowhere (SR-119). A goal that the relay delivered to
        the server must have a history, so a scan that sees nothing is not taken for a clean one."""
        if self.temporal_address == self.temporal.address:
            told = {w for e, w in self._received().items() if e not in self._received_before_a_loss}
            until(lambda: told <= {i for i, _ in self.temporal.all_runs(self.since)}, 20, "a history of every goal that was delivered")
        out = []
        for identifier, run in self.temporal.all_runs(self.since):
            if identifier in self.own_forgery:
                continue
            events = self.temporal.history(identifier, run)
            out += [f"{identifier}: {p}" for p in history_problems(
                events, markers=(MARKER, socket.gethostname(), *self.secrets), forged=self.temporal.forged)]
        return out

    # -- content ------------------------------------------------------------------------------------
    def tenant(self, tenant: uuid.UUID, status: str = "active") -> None:
        self.db.insert("tenants", build_row("tenants", tenant) | {"status": status})

    @staticmethod
    def goal(cast: Cast, tenant: uuid.UUID = TA) -> str:
        """Through the API, with the marker in ``original_intent``."""
        return create_goal(cast.url, cast.token("business_owner", tenant=str(tenant)), MARKER)

    def goals_of(self, *tenants: uuid.UUID) -> list[str]:
        """One new goal for each name in the list, from an API that is gone again afterwards."""
        with self.api() as cast:
            return [self.goal(cast, t) for t in tenants]

    def set_goal(self, goal: str, *, deadline: str | None = None, **columns: Any) -> None:
        """Operator SQL for a state that no path of S03 makes, or a deadline that is near. ``deadline``: an interval from now."""
        sets = [f"{k} = NULL" if v is None else f"{k} = '{v}'" for k, v in columns.items()]
        sets += [f"deadline = now() + interval '{deadline}'"] if deadline else []
        self.db.sql(f"UPDATE goals SET {', '.join(sets)} WHERE id = '{goal}';")

    def tenant_of(self, goal: str) -> str:
        return self.db.one(f"SELECT tenant_id FROM goals WHERE id = '{goal}'")

    def workflow(self, goal: str) -> str:
        return workflow_id(self.tenant_of(goal), goal)

    # -- evidence -----------------------------------------------------------------------------------
    def state(self, goal: str) -> tuple[str, int]:
        status, version = self.db.sql(f"SELECT status, row_version FROM goals WHERE id = '{goal}'")[0]
        return status, int(version)

    def ops(self, goal: str) -> list[str]:
        return [k for (k,) in self.db.sql(
            f"SELECT operation_key FROM goal_operations WHERE goal_id = '{goal}' ORDER BY created_at, operation_key")]

    def events(self, goal: str) -> list[str]:
        return [t for (t,) in self.db.sql(f"SELECT event_type FROM domain_events WHERE aggregate_id = '{goal}' ORDER BY aggregate_version")]

    def image(self) -> list[list[str]]:
        """NOEFFECT: everything that an activity could change."""
        return [*self.goals(), *self.db.sql(
            "SELECT 'o', md5(string_agg(o::text, '|' ORDER BY o::text)) FROM goal_operations o UNION ALL "
            "SELECT 'x', md5(string_agg(e.id::text, '|' ORDER BY e.id)) FROM outbox_events e")]

    @contextmanager
    def no_effect(self) -> Iterator[None]:
        before = self.image()
        yield
        assert self.image() == before

    def planned(self, goal: str) -> bool:
        """Where a goal comes to rest that nobody touches: in running, and the answers that ended its plan and its two tasks are used.
        A lost call has another number of the run, so the last part of the keys is not compared."""
        phases = {k.rsplit(":", 1)[0] for k in self.ops(goal)}
        return self.state(goal)[0] == "running" and {k.rsplit(":", 1)[0] for k in USED} <= phases

    def wait_planned(self, *goals: str, timeout: float = 60) -> None:
        try:
            until(lambda: all(self.planned(g) for g in goals), timeout, "every goal in running, with its plan and its two tasks done")
        except AssertionError as exc:
            raise AssertionError(f"{exc}\n{self.why_not_planned(*goals)}") from None

    def why_not_planned(self, *goals: str) -> str:
        """For a failure message: IDs, states, times and exit codes, never content. Each fact is read for itself, so that one that
        cannot be read does not hide the others."""
        def pending(goal: str) -> Any:
            async def read(c: Any) -> Any:
                d = (await c.get_workflow_handle(self.workflow(goal)).describe()).raw_description
                task = d.pending_workflow_task
                return ([(a.activity_type.name, a.state, a.attempt) for a in d.pending_activities],
                        (task.state, task.attempt) if d.HasField("pending_workflow_task") else None)
            return self.temporal.call(read, 10)

        def end(process: Process) -> Any:
            lines = process.read("out").splitlines()
            return process.popen.poll(), lines[-2:], process.read("err")[-200:]

        facts: list[tuple[str, Any]] = [(f"{n} (exit code, None = running; last lines)", lambda p=p: end(p)) for n, p in self.running]
        for g in goals:
            facts += [(f"goal {g}", lambda g=g: (self.state(g), self.ops(g))), (f"its open activities and workflow task {g}", lambda g=g: pending(g))]
        facts += [("outbox: goal, version, attempts, lease, next attempt, published", lambda: self.db.sql(
                      "SELECT aggregate_id, aggregate_version, attempts, claimed_until, next_attempt_at, published_at FROM outbox_events ORDER BY occurred_at")),
                  ("pollers", lambda: self.temporal.cli("task-queue", "describe", "--task-queue", "goal_control")),
                  ("now", lambda: self.db.one("SELECT now()"))]
        out = []
        for what, read in facts:
            try:
                out.append(f"{what}: {read()}")
            except Exception as exc:  # noqa: BLE001 (this only explains a failure)
                out.append(f"{what}: not readable ({type(exc).__name__})")
        text = "\n".join(out)
        for secret in (*self.secrets, MARKER):
            text = text.replace(secret, "***")
        return text

    def delivered(self) -> bool:
        return self.db.one("SELECT count(*) FROM outbox_events WHERE published_at IS NULL") == "0"

    def problems(self, *allow: str) -> list[str]:
        """ONEEFFECT for the whole database: keys, transitions, events, versions and states fit together."""
        assert set(allow) <= set(_PROBLEMS)
        return [f"{what}: {rows[:3]}" for what, query in _PROBLEMS.items() if what not in allow and (rows := self.db.sql(query))]

    def consistent(self, *allow: str) -> None:
        assert (problems := self.problems(*allow)) == [], problems

    def match(self) -> None:
        """No lost goal: every open goal has one open workflow of ours, and every open workflow has an open goal."""
        goals = {workflow_id(t, g) for t, g in self.db.sql(f"SELECT tenant_id, id FROM goals WHERE status IN {_OPEN_SQL}")}
        until(lambda: set(self.temporal.open_workflows()) == goals, 20, "open goals and open workflows are the same set")

    def inbox_is_exact(self) -> None:
        """One receipt of the live consumer for each published event, and no other."""
        published = Counter((e.tenant, CONSUMER, e.id) for e in self.queue().values() if e.published)
        assert published and self.inbox() == published


def work(version: int = 1) -> list[str]:
    """``ops`` of a goal that was accepted with this version, once nothing is left to do: every key exactly once, in this order."""
    return [f"planning:{version}", f"plan_accepted:{version + 1}", *USED]


def findings(run: Run) -> Counter:
    """(finding, event, goal or workflow ID) of each alert line of the monitor."""
    alerts = [r for r in run.records if r.get("finding")]
    assert all(r["level"] == "ERROR" for r in alerts), alerts
    return Counter((r["finding"], r.get("event_id") or r.get("goal_id") or r.get("workflow_id")) for r in alerts)


def kinds(run: Run) -> set[str]:
    return {f for f, _ in findings(run)}


def settle(seconds: float) -> None:
    """Only to give something that must NOT happen the time to happen."""
    time.sleep(seconds)
