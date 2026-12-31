"""The real S04 processes on a database and a Temporal server of their own (QA-owned; S04_SECURITY_TEST_LIST.md sections 3 and 7).

``AgentStage`` adds the agent worker to the ``Stage`` of S03, with a script for its mock and a record of every request (MOCKLOG). The
record holds goal texts, so it lies in a temporary directory that is deleted with the test, and nothing of it is ever printed: ``asked``
gives it to a test that compares, and only counts and names go into an error. ``close`` checks what holds for every test: the counters
equal the ledger, each request has its claim, and no marker is in a history or an output.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from revenueos_testlib import report_blocked

from . import _s03
from ._relay import TEMPORAL_ENV, Process
from ._s02 import RUN_KEY
from ._s03 import ACTIVITY, RELAY, WORKFLOW, Stage
from ._s04 import Ledger
from ._scratch import Scratch
from ._temporal import Temporal, until

AGENT = "agent-worker"
AGENT_COMMAND, AGENT_DSN = "REVENUEOS_AGENT_WORKER_RUN_CMD", "REVENUEOS_AGENT_DATABASE_URL"
SCRIPT, REQUEST_LOG = "REVENUEOS_MOCK_SCRIPT", "REVENUEOS_MOCK_REQUEST_LOG"
S04_ENV = (*_s03.S03_ENV, AGENT_COMMAND)
_K = ", ".join(RUN_KEY)

# Everything that a finished run may leave in the seven tables (design sections 2, 5 and 7). Each query names what is wrong.
PROBLEMS = {
    "a goal with two plans": "SELECT goal_id, count(*) FROM goal_plans GROUP BY 1 HAVING count(*) > 1",
    "a goal in running without a plan": "SELECT id FROM goals WHERE status = 'running' AND id NOT IN (SELECT goal_id FROM goal_plans)",
    "a plan without its event, or an event without its plan": """
        SELECT p.goal_id, e.aggregate_id FROM goal_plans p FULL JOIN (SELECT * FROM domain_events WHERE event_type = 'goal.plan_accepted') e
            ON e.aggregate_id = p.goal_id AND e.tenant_id = p.tenant_id WHERE p.goal_id IS NULL OR e.id IS NULL""",
    "a goal with two open runs": f"""
        SELECT goal_id, count(*) FROM agent_runs LEFT JOIN usage_settlements s USING ({_K}) WHERE s.outcome IS NULL GROUP BY 1 HAVING count(*) > 1""",
    "a tool that ran without its two permissions": f"""
        SELECT t.goal_id, t.phase, t.run_no FROM tool_calls t LEFT JOIN policy_decisions d
            ON (d.tenant_id, d.goal_id, d.phase, d.run_no) = (t.tenant_id, t.goal_id, t.phase, t.run_no) AND d.decision = 'allow'
         GROUP BY t.{_K.replace(", ", ", t.")} HAVING count(DISTINCT d.decision_phase) <> 2""",
    # Every key has the number of its run, so the database permits two for one phase: right after a refusal, wrong after the answer that ended it.
    "an answer that was used after its plan was stored or its task had ended": """
        SELECT o.goal_id, o.operation_key FROM goal_operations o JOIN goal_plans p USING (tenant_id, goal_id)
         WHERE o.operation_key ~ '^used:plan:' AND o.created_at > p.created_at
        UNION ALL
        SELECT o.goal_id, o.operation_key FROM goal_operations o
          JOIN goal_operations e ON (e.tenant_id, e.goal_id) = (o.tenant_id, o.goal_id) AND e.operation_key <> o.operation_key
           AND e.created_at <= o.created_at AND split_part(e.operation_key, ':', 3) = split_part(o.operation_key, ':', 3)
          JOIN model_calls c ON (c.tenant_id, c.goal_id) = (e.tenant_id, e.goal_id) AND e.operation_key = 'used:' || c.phase || ':' || c.run_no
         WHERE o.operation_key ~ '^used:task:' AND e.operation_key ~ '^used:task:' AND c.answer ->> 'kind' = 'finish'""",
    "the same step done twice": "SELECT goal_id, phase, count(*) FROM tool_calls GROUP BY 1, 2 HAVING count(*) > 1",
    "a lost call that is not charged in full": "SELECT goal_id, phase FROM usage_settlements WHERE outcome IN ('unknown', 'stopped') "
                                               "AND charged_minor <> 410",
}


class AgentStage(Stage):
    def __init__(self, scratch: Scratch, template: str, temporal: Temporal) -> None:
        super().__init__(scratch, template, temporal)
        self.dsn["agent"] = scratch.ok("dsn", "agent", self.db.name).strip()
        self.secrets += (self.dsn["agent"].split("://", 1)[1].split("@", 1)[0].split(":", 1)[1],)
        self.ledger = Ledger(self.db)
        self._folder = tempfile.TemporaryDirectory(prefix="qa-mock-")
        self._logs: list[Path] = []
        self.moved = 0  # by ``calls_are_lost``
        self.by_the_operator: set[str] = set()  # entries of ``PROBLEMS`` that the test itself has made with SQL

    # -- processes ----------------------------------------------------------------------------------
    def start(self, name: str, *args: str, change: str | None = None, **extra: Any) -> Process:
        return self.agent(change=change, **extra) if name == AGENT else super().start(name, *args, change=change, **extra)

    def fleet(self, *names: str, **extra: Any) -> None:
        super().fleet(*(names or (RELAY, WORKFLOW, ACTIVITY, AGENT)), **extra)

    def agent(self, script: str | None = None, *, change: str | None = None, **extra: Any) -> Process:
        """``change`` as in ``Stage.start``."""
        if not (command := shlex.split(os.environ[AGENT_COMMAND])) or not Path(command[0]).exists():
            report_blocked("the process revenueos-agent-worker does not exist yet (work package A7)")
        self._logs.append(Path(self._folder.name) / f"requests-{len(self._logs)}.jsonl")
        strings = {AGENT_DSN: self.dsn["agent"], TEMPORAL_ENV: self.temporal_address, REQUEST_LOG: str(self._logs[-1])}
        if script:
            strings[SCRIPT] = script
        if change is not None:
            command = [sys.executable, "-c", f"import sys, revenueos_workers.agent_worker as m\n{change}\nsys.exit(m.main(sys.argv[1:]))"]
        process = Process(command, self.environment(strings, extra), self.secrets)
        self.running.append((AGENT, process))
        return process

    def all(self, script: str | None = None, **extra: Any) -> Process:
        """The four processes that work on goals. Returns the agent worker."""
        self.fleet(RELAY, WORKFLOW, ACTIVITY, **extra)
        return self.agent(script)

    # -- evidence -----------------------------------------------------------------------------------
    def asked(self) -> list[dict]:
        """MOCKLOG: every request of every agent worker of this test."""
        return [json.loads(line) for path in self._logs if path.exists() for line in path.read_text(encoding="utf-8").splitlines()]

    def calls(self, goal: str) -> list[tuple]:
        """Every run of the goal with its call and its settlement. (``runs`` are the finished processes.)"""
        return self.ledger.runs(goal)

    def wait(self, goal: str, *states: str, timeout: float = 60) -> tuple[str, int]:
        until(lambda: self.state(goal)[0] in states, timeout, f"goal in {states}, it is in {self.state(goal)[0]}")
        return self.state(goal)

    def tasks_done(self, goal: str) -> bool:
        """Every task of the plan has an answer ``finish``, and nothing is open."""
        return self.db.one(
            f"SELECT count(*) = (SELECT jsonb_array_length(plan -> 'tasks') FROM goal_plans WHERE goal_id = '{goal}') FROM model_calls "
            f"JOIN usage_settlements s USING ({_K}) WHERE goal_id = '{goal}' AND answer ->> 'kind' = 'finish'") == "t"

    def wait_done(self, *goals: str, timeout: float = 90) -> None:
        until(lambda: all(self.state(g)[0] == "running" and self.tasks_done(g) for g in goals), timeout, "every goal in running with its tasks done")

    def calls_are_lost(self, *goals: str) -> None:
        """The agent worker was killed. The 150 s in which its call could still answer are over at once: the operator moves the times of
        each goal with a lost call, and ``moved`` counts them. Lost is, in the database: ``model_calls.claimed_by`` is ``agent``, its ``outcome``
        and so its ``answer`` are empty, and ``usage_settlements`` has no row. A call that is answered and not settled yet is not lost: moved
        often enough, its tool request would be older than 450 s, and by section 7.2 the step would rightly be asked and paid again."""
        for goal in goals:
            if any(claimed_by == "agent" and outcome is None and settled is None for _, _, claimed_by, outcome, _, settled, _ in self.calls(goal)):
                self.ledger.move(uuid.UUID(goal), 151)
                self.moved += 1

    def settled(self, goal: str) -> bool:
        calls = self.calls(goal)
        return bool(calls) and all(r[5] is not None for r in calls)

    def claimed(self, goal: str, phase: str = "plan") -> bool:
        return any(r[0] == phase and r[2] == "agent" and r[3] is None for r in self.calls(goal))

    def agent_problems(self) -> list[str]:
        assert self.by_the_operator <= set(PROBLEMS)
        return [f"{what}: {rows[:3]}" for what, query in PROBLEMS.items() if what not in self.by_the_operator and (rows := self.db.sql(query))]

    def match_agent(self) -> None:
        assert (problems := self.agent_problems()) == [], problems
        self.ledger.books()
        claims = int(self.db.one("SELECT count(*) FROM model_calls WHERE claimed_by = 'agent'"))
        assert len(self.asked()) <= claims, "more requests than claims"

    def close(self) -> None:
        try:
            self.end_all()
            self.match_agent()
            super().close()
        finally:
            self.ledger.close()
            self._folder.cleanup()
