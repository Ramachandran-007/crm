"""Self-tests of the S03 source checks and of ``make worker``: each rule must be able to fail (S03-SEC-19, -21, -24, -48,
-50, -56; N3-20, N3-21, N3-29, N3-30). Written with the checks (S03-T7b); taken over and reviewed by QA
(T8); the states (S03-SEC-18) are QA's own.

Everything runs on small trees in temporary folders. The checks of the repository itself are ``make scan-source`` and
``make scan-one-writer``. No container is started.
"""

from __future__ import annotations

import ast
import base64
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ORCH = "packages/orchestrator/src/revenueos_orchestrator"
PERSISTENCE = "packages/persistence/src/revenueos_persistence"


def _tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _check(name: str, root: Path, *args: str) -> tuple[int, str]:
    command = [sys.executable, "-I", str(HERE / f"check_{name}.py"), "--root", str(root), *args]
    r = subprocess.run(command, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


# ---- imports -------------------------------------------------------------------------------------------------------
GOOD_IMPORTS = {
    f"{ORCH}/__init__.py": '"""Docstring."""\n',
    f"{ORCH}/goal_workflow.py": (
        "from __future__ import annotations\n"
        "from datetime import timedelta\n"
        "from temporalio import workflow\n"
        "from temporalio.common import RetryPolicy\n"
        "with workflow.unsafe.imports_passed_through():\n"
        "    from revenueos_contracts import GoalRef\n"
        "from . import timers\n"
        "@workflow.defn\nclass GoalWorkflow:\n    def now(self): return workflow.now()\n"
    ),
    f"{ORCH}/timers.py": "from datetime import timedelta\n",
    f"{ORCH}/activities.py": "import sqlalchemy\nfrom revenueos_persistence import tenant_transaction\nfrom temporalio import activity\n",
    "apps/workers/src/revenueos_workers/workflow_worker.py": "from temporalio.worker import Worker\nimport revenueos_orchestrator\n",
    "apps/api/src/revenueos_api/app.py": "import fastapi\n",
    "packages/contracts/src/revenueos_contracts/__init__.py": "import pydantic\n",
}


@pytest.mark.S03_SEC_21
@pytest.mark.S03_SEC_56
def test_imports_the_good_tree_passes(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_IMPORTS)
    code, out = _check("imports", tmp_path)
    assert code == 0 and "7 file(s), 1 workflow module(s), 1 workflow class(es), 0 finding(s)" in out, out


@pytest.mark.S03_SEC_56
@pytest.mark.parametrize("path", ["apps/api/src/revenueos_api/app.py", "packages/contracts/src/revenueos_contracts/x.py",
                                  "packages/persistence/tests/test_x.py"])
@pytest.mark.parametrize("line", ["import temporalio", "from temporalio.client import Client",
                                  "import importlib\nimportlib.import_module('temporalio')", "import revenueos_orchestrator"])
def test_imports_temporal_outside_its_two_members_fails(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, GOOD_IMPORTS | {path: line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and f"FINDING {path}:" in out and "may be imported only in" in out, out


@pytest.mark.S03_SEC_21
@pytest.mark.parametrize(
    "line",
    ["import sqlalchemy", "import revenueos_persistence", "from revenueos_persistence import tenant_transaction",
     "import socket", "import httpx", "import random", "import time", "import os", "from temporalio.client import Client",
     "from temporalio import client", "from . import activities", "from .activities import x",
     "with workflow.unsafe.imports_passed_through():\n    from . import activities",
     "def f():\n    import sqlalchemy", "__import__('sqlalchemy')", "open('x')",
     # Section 7 of the S03 security review: network, subprocess, thread and clock through modules that are allowed.
     *(f"import asyncio\nasyncio.{name}()" for name in (
         "open_connection", "open_unix_connection", "start_server", "start_unix_server", "create_subprocess_exec",
         "create_subprocess_shell", "to_thread", "run_coroutine_threadsafe")),
     *(f"import asyncio\nasyncio.get_running_loop().{name}()" for name in (
         "run_in_executor", "create_connection", "create_server", "create_datagram_endpoint", "subprocess_exec")),
     "from asyncio import to_thread", "from asyncio import open_connection as x", "from asyncio import subprocess",
     "from asyncio import *", "import asyncio as a\nf = a.to_thread",
     "import datetime\ndatetime.datetime.now()", "import datetime as d\nd.date.today()",
     "from datetime import datetime\ndatetime.now()", "from datetime import datetime as D\nf = D.now",
     "from datetime import datetime\ndatetime.utcnow()", "from datetime import date\ndate.today()",
     "from datetime import datetime\nd = datetime\nd.now()", "import time\ntime.time()", "from time import time"],
)
@pytest.mark.parametrize("where", ["goal_workflow.py", "timers.py", "__init__.py"])
def test_imports_a_side_door_in_workflow_code_fails(tmp_path: Path, where: str, line: str) -> None:
    """In the workflow module itself, in a helper it imports, and in the package that both belong to."""
    name = f"{ORCH}/{where}"
    _tree(tmp_path, GOOD_IMPORTS | {name: GOOD_IMPORTS[name] + line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and "workflow code may not" in out and "goal_workflow.py)" in out, out


@pytest.mark.S03_SEC_21
@pytest.mark.parametrize(
    "line",
    ["with workflow.unsafe.sandbox_unrestricted():\n    pass", "from temporalio.worker import UnsandboxedWorkflowRunner",
     "@workflow.defn(sandboxed=False)\nclass W: ...", "with workflow.unsafe.imports_passed_through():\n    import httpx",
     "r.with_passthrough_modules('httpx')", "r.with_passthrough_modules(*names)", "r.with_passthrough_all_modules()"],
)
def test_imports_the_sandbox_cannot_be_opened(tmp_path: Path, line: str) -> None:
    path = "apps/workers/src/revenueos_workers/workflow_worker.py"
    _tree(tmp_path, GOOD_IMPORTS | {path: line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and f"FINDING {path}:" in out and "sandbox:" in out, out


@pytest.mark.S03_SEC_21
@pytest.mark.parametrize("member", [ORCH, "apps/workers/src/revenueos_workers", "packages/orchestrator/tests"])
@pytest.mark.parametrize("line", ["import temporalio", "import temporalio as t", "from temporalio import *", "import os, temporalio"])
def test_imports_temporalio_must_name_its_submodule(tmp_path: Path, member: str, line: str) -> None:
    _tree(tmp_path, GOOD_IMPORTS | {f"{member}/x.py": line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and f"FINDING {member}/x.py:1: name the submodule" in out, out


@pytest.mark.S03_SEC_21
@pytest.mark.parametrize(
    "text",
    ["import temporalio\n@temporalio.workflow.defn\nclass W: ...", "import temporalio.client\n@temporalio.workflow.defn\nclass W: ...",
     "import temporalio.client as c\nimport temporalio.worker\n@temporalio.workflow.defn(name='x')\nclass W: ...",
     "from .again import workflow\n@workflow.defn\nclass W: ...", "from .again import defn\n@defn\nclass W: ...",
     "from .again import defn as d\n@d\nclass W: ...", "from . import again\nmark = again.workflow.defn\n@mark\nclass W: ...",
     "from .again import workflow\nclass X: ...\nW = workflow.defn(X)"],
)
def test_imports_a_workflow_outside_a_workflow_module_fails(tmp_path: Path, text: str) -> None:
    """The reviewer's probe: such a module escaped every workflow rule, here with sqlalchemy and socket."""
    again = "from temporalio import workflow\nfrom temporalio.workflow import defn\n"
    _tree(tmp_path, GOOD_IMPORTS | {f"{ORCH}/again.py": again, f"{ORCH}/hidden.py": f"import sqlalchemy, socket\n{text}\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and f"FINDING {ORCH}/hidden.py:" in out and "outside a workflow module" in out, out


@pytest.mark.S03_SEC_21
@pytest.mark.S03_SEC_56
def test_imports_nothing_to_look_at_is_no_pass(tmp_path: Path) -> None:
    assert _check("imports", tmp_path)[0] == 2
    _tree(tmp_path, {f"{ORCH}/goal_workflow.py": "x = 1\n"})
    code, out = _check("imports", tmp_path)
    assert code == 2 and "no workflow class" in out, out
    _tree(tmp_path, {f"{ORCH}/goal_workflow.py": "from temporalio import workflow\n"})
    code, out = _check("imports", tmp_path)
    assert code == 2 and "no workflow class" in out, out


# ---- one writer ----------------------------------------------------------------------------------------------------
GOOD_WRITER = {
    f"{PERSISTENCE}/goal_writes.py": (
        'A = "UPDATE goals SET status = :s"\nB = "INSERT INTO domain_events (id) VALUES (:id)"\n'
        'C = "INSERT INTO outbox_events (id) VALUES (:id)"\n'
    ),
    f"{PERSISTENCE}/seed.py": 'A = "UPDATE goals SET x = 1"\n',
    f"{PERSISTENCE}/migrations/versions/0004.py": 'A = "INSERT INTO domain_events SELECT 1"\n',
    "apps/api/tests/test_x.py": 'A = "UPDATE goals SET x = 1"\n',
    "apps/api/src/revenueos_api/store.py": (
        '"""Uses UPDATE goals through goal_writes."""\nA = "SELECT 1 FROM goals FOR UPDATE OF goals"\n'
        'B = "INSERT INTO goals (id) VALUES (:id)"\nC = f"INSERT INTO audit_log ({x}) VALUES (1)"\n'
        'D = "INSERT INTO x VALUES (1) ON CONFLICT DO UPDATE SET a = 1"\n'
    ),
    "apps/workers/src/revenueos_workers/queue.py": 'A = "UPDATE outbox_events SET attempts = 1"\n',
    f"{ORCH}/activities.py": 'A = "INSERT INTO goal_operations (tenant_id) VALUES (:t) ON CONFLICT DO NOTHING"\n',
}


@pytest.mark.S03_SEC_19
def test_one_writer_the_good_tree_passes(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_WRITER)
    code, out = _check("one_writer", tmp_path)
    assert code == 0 and "4 file(s) scanned, 0 finding(s)" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("path", ["apps/api/src/revenueos_api/x.py", f"{ORCH}/x.py", f"{PERSISTENCE}/sql/x.sql"])
@pytest.mark.parametrize(
    "sql", ["UPDATE goals SET status = 'failed'", "update\n  only public.goals set x = 1", 'UPDATE "goals" SET x = 1',
            "DELETE FROM goals", "WITH x AS (UPDATE goals SET a = 1 RETURNING id) SELECT 1", "UPDATE /* a */ goals SET x = 1",
            "INSERT INTO domain_events (id) VALUES (1)", "INSERT INTO outbox_events (id) VALUES (1)",
            "MERGE INTO outbox_events USING x ON true"],
)
def test_one_writer_a_second_writer_fails(tmp_path: Path, path: str, sql: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {path: sql if path.endswith(".sql") else f"A = {sql!r}\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and f"FINDING {path}:" in out and "1 finding(s)" in out, out


# The S04 tables: who may write each, and how. A second copy of OWNERS in the check, typed here on purpose.
PLANS, LEDGER, POLICY, AGENTS = (f"packages/{p}/src/revenueos_{p}/x.py" for p in ("orchestrator", "usage", "policy", "agents"))
API = "apps/api/src/revenueos_api/x.py"
S04_WRITES = {
    "goal_plans": {PLANS: "insert"}, "agent_runs": {LEDGER: "insert"}, "usage_settlements": {LEDGER: "insert"},
    "spend_days": {LEDGER: "insert nothing update"}, "spend_months": {LEDGER: "insert nothing update"},
    "tool_calls": {POLICY: "insert"}, "policy_decisions": {POLICY: "insert"},
    "model_calls": {AGENTS: "insert update", LEDGER: "insert nothing"},
}
# Each statement -> what it does. Every part that the package may not do is one finding.
STATEMENTS = {
    "INSERT INTO {} (a) VALUES (1)": "insert", "UPDATE {} SET a = 1": "update",
    "INSERT INTO {} (a) VALUES (1) ON CONFLICT (a) DO NOTHING RETURNING a": "insert nothing",
    "insert into {} (a) values (1) on conflict (a) do update set a = 2": "insert change",
    "DELETE FROM {}": "delete", "TRUNCATE {}": "truncate", "COPY {} FROM STDIN": "copy",
    "MERGE INTO {} USING x ON true WHEN MATCHED THEN DELETE": "merge",
}
MEMBERS = [PLANS, LEDGER, POLICY, AGENTS, API, f"{PERSISTENCE}/x.py", f"{PERSISTENCE}/goal_writes.py",
           "packages/contracts/src/a/x.py", "apps/workers/src/revenueos_workers/x.py"]


def _with(root: Path, path: str, *sql: str) -> tuple[int, str]:
    _tree(root, GOOD_WRITER | {path: GOOD_WRITER.get(path, "") + "".join(f"Z = {s!r}\n" for s in sql)})
    return _check("one_writer", root)


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("table", S04_WRITES)
def test_one_writer_each_s04_table_is_written_only_by_its_package(tmp_path: Path, table: str) -> None:
    for i, path in enumerate(MEMBERS):
        code, out = _with(tmp_path / str(i), path, *(s.format(table) for s in STATEMENTS))
        first = GOOD_WRITER.get(path, "").count("\n") + 1
        may = S04_WRITES[table].get(path, "").split()
        want = {n: len([part for part in parts.split() if part not in may]) for n, parts in enumerate(STATEMENTS.values(), first)}
        assert {n: out.count(f"FINDING {path}:{n}:") for n in want} == want and f"{sum(want.values())} finding(s)" in out, (path, out)
        assert code == 1


@pytest.mark.S03_SEC_19
def test_one_writer_each_owners_own_statements_pass(tmp_path: Path) -> None:
    own: dict[str, list[str]] = {}
    for table, owners in S04_WRITES.items():
        for path, may in owners.items():
            own.setdefault(path, []).extend(s.format(table) for s, parts in STATEMENTS.items() if {*parts.split()} <= {*may.split()})
    _tree(tmp_path, GOOD_WRITER | {path: "".join(f"Z = {s!r}\n" for s in sql) for path, sql in own.items()})
    code, out = _check("one_writer", tmp_path)
    assert code == 0 and len(own) == 4 and sum(map(len, own.values())) == 15, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("path,line", [
    (API, '"INSERT INTO agent_runs (a) VALUES (1)"'), (PLANS, '"INSERT INTO tool_calls (a) VALUES (1)"'),
    (PLANS, '"INSERT INTO policy_decisions (a) VALUES (1)"'), (PLANS, '"INSERT INTO usage_settlements (a) VALUES (1)"'),
    (PLANS, '"INSERT INTO spend_days (a) VALUES (1)"'), (POLICY, '"INSERT INTO goal_plans (a) VALUES (1)"'),
    (LEDGER, '"UPDATE usage_settlements SET a = 1"'), (LEDGER, '"DELETE FROM spend_days"'), (AGENTS, '"UPDATE agent_runs SET a = 1"'),
    (f"{PERSISTENCE}/goal_writes.py", '"INSERT INTO model_calls (a) VALUES (1)"'), (LEDGER, 'f"UPDATE {t} SET a = 1"'),
    (API, '"UPDATE tenants SET effect_lock = 0"'), (LEDGER, "\"update only public.tenants set name = 'x'\""),
    (f"{PERSISTENCE}/goal_writes.py", '"UPDATE tenants SET a = 1"'), (API, '"DELETE FROM tenants"'),
    (API, '"INSERT INTO tenants (a) VALUES (1) ON CONFLICT (a) DO UPDATE SET a = 1"'),
])
def test_one_writer_a_write_in_the_wrong_place_is_one_finding(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {path: GOOD_WRITER.get(path, "") + f"Z = {line}\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "1 finding(s)" in out and f"FINDING {path}:" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_text_without_a_write_passes(tmp_path: Path) -> None:
    reads = ("SELECT id FROM goals", "SELECT 1 FROM tenants WHERE id = :t FOR SHARE", "", "ON CONFLICT DO NOTHING", "spend_days")
    code, out = _with(tmp_path, LEDGER, *reads)
    assert code == 0 and "0 finding(s)" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("sql", [
    "INSERT INTO public.goal_plans (a) VALUES (1) ON CONFLICT DO UPDATE SET a = 2", 'UPDATE ONLY "goal_plans" SET a = 1',
    "WITH x AS (INSERT INTO goal_plans (a) VALUES (1)) INSERT INTO goal_operations (a) VALUES (1) ON CONFLICT (a) DO UPDATE SET a = 1",
    "INSERT INTO goals (a) VALUES (1)", "INSERT INTO audit_log (a) VALUES (1)", "INSERT INTO goal_plans_old (a) VALUES (1)",
    "INSERT INTO goal_plans (a) VALUES (1) ON CONFLICT DO NOTHING",
])
def test_one_writer_the_orchestrator_only_adds_plans_and_operations(tmp_path: Path, sql: str) -> None:
    code, out = _with(tmp_path, PLANS, sql)
    assert code == 1 and "1 finding(s)" in out and f"FINDING {PLANS}:1:" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_an_insert_that_changes_a_goal_is_an_update(tmp_path: Path) -> None:
    sql = "INSERT INTO goals (id) VALUES (1)\nON CONFLICT (id) DO UPDATE SET x = 1"
    code, out = _with(tmp_path, API, sql)
    assert code == 1 and "ON CONFLICT DO UPDATE goals belongs only in" in out and "1 finding(s)" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_knows_every_table_of_the_s04_migration() -> None:
    migration = (REPO / PERSISTENCE / "migrations/versions/0005_s04_planner.py").read_text(encoding="utf-8")
    assert set(re.findall(r"CREATE TABLE (\w+)", migration)) == set(S04_WRITES)


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize(
    "line",
    ['f"INSERT INTO {t} (id) VALUES (1)"', '"UPDATE " + t + " SET x = 1"', '"UPDATE {} SET x = 1".format(t)',
     '"UPDATE %s SET x = 1" % t', '"UPDATE " + "goals SET x = 1"', '"UPDATE " "goals SET x = 1"', 'f"UPDATE goals SET {c} = 1"'],
)
def test_one_writer_a_hidden_table_name_fails(tmp_path: Path, line: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {"apps/api/src/revenueos_api/x.py": f"A = {line}\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "FINDING apps/api/src/revenueos_api/x.py:1:" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_builders_other_orchestrator_writes_and_a_lost_module_fail(tmp_path: Path) -> None:
    lost = {k: v for k, v in GOOD_WRITER.items() if not k.endswith("goal_writes.py")}
    _tree(tmp_path, lost | {"apps/api/src/a/x.py": "from sqlalchemy.dialects.postgresql import insert\n",
                            f"{ORCH}/x.py": 'A = "INSERT INTO consumer_inbox VALUES (1)"\n'})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "hides the table" in out and "writes only goal_operations" in out, out
    assert out.count("goal_writes.py: does not hold") == 3, out
    assert _check("one_writer", tmp_path / "empty")[0] == 2


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize(
    "text",
    ["import sqlalchemy as sa\nsa.{}(t)", "import sqlalchemy\nsqlalchemy.{}(t)", "import sqlalchemy as sa\nf = sa.{}",
     "from sqlalchemy.dialects import postgresql as pg\npg.{}(t)", "import sqlalchemy.dialects.postgresql\nsqlalchemy.dialects.postgresql.{}(t)",
     "goals.{}()", "table('goals').{}()", "goals.{}().values(x=1)", "from sqlalchemy import {} as x"],
)
@pytest.mark.parametrize("verb", ["insert", "update", "delete", "merge"])
def test_one_writer_sqlalchemy_builders_in_any_static_form_fail(tmp_path: Path, text: str, verb: str) -> None:
    if verb == "merge" and text.startswith(("goals", "table")):
        text = "import sqlalchemy as s\nx = s.sql.{}(t)"  # merge without arguments is no SQLAlchemy form
    _tree(tmp_path, GOOD_WRITER | {"apps/api/src/a/x.py": text.format(verb) + "\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "FINDING apps/api/src/a/x.py:" in out and "hides the table" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_python_methods_of_the_same_name_pass(tmp_path: Path) -> None:
    text = "import hashlib\nh = hashlib.sha256()\nh.update(b'x')\n{}.update(a=1)\n[].insert(0, 1)\n"
    _tree(tmp_path, GOOD_WRITER | {"apps/api/src/a/x.py": "from sqlalchemy import text\nimport sqlalchemy.exc as e\n" + text})
    code, out = _check("one_writer", tmp_path)
    assert code == 0, out


# SR-128: three static forms that the check did not see
@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("path", ["apps/api/src/revenueos_api/x.py", f"{ORCH}/x.py"])
@pytest.mark.parametrize("line", ["b'UPDATE goals SET x = 1'", "b'INSERT INTO domain_events (id) VALUES (1)'", "b'UPDATE %s SET x = 1' % t",
                                  "b'UPDATE ' + b'goals SET x = 1'", "b'INSERT INTO ' + t", "b'\\xff UPDATE goals SET x = 1'"])
def test_one_writer_sr128_a_bytes_literal_is_sql_too(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {path: f"A = {line}\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and f"FINDING {path}:1:" in out and "1 finding(s)" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("text", ["from sqlalchemy.sql.dml import {}\n{}(t)", "from sqlalchemy import {} as x\nx(t)",
                                  "from sqlalchemy.dialects.postgresql.dml import {}", "from sqlalchemy.sql import dml\ndml.{}(t)",
                                  "import sqlalchemy.sql.dml\nsqlalchemy.sql.dml.{}(t)"])
@pytest.mark.parametrize("name", ["Insert", "Update", "Delete"])
def test_one_writer_sr128_the_statement_classes_are_builders(tmp_path: Path, text: str, name: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {"apps/api/src/a/x.py": text.replace("{}", name) + "\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "FINDING apps/api/src/a/x.py:" in out and f"SQLAlchemy {name}" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("folder", ["apps/api/src/revenueos_api/tests", "apps/api/src/tests", f"{ORCH}/tests/a", "apps/tests",
                                    f"{PERSISTENCE}/sql/tests", "packages/tests", "apps/api/src/a/node_modules", "apps/api/src/.venv"])
def test_one_writer_sr128_only_a_members_own_tests_folder_is_skipped(tmp_path: Path, folder: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {f"{folder}/w.py": 'A = "UPDATE goals SET x = 1"\n'})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and f"FINDING {folder}/w.py:1: UPDATE goals" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("folder", ["apps/api/tests", "packages/persistence/tests/deep", "apps/api/.venv/lib/x"])
def test_one_writer_sr128_a_members_own_tests_stay_outside(tmp_path: Path, folder: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {f"{folder}/w.py": 'A = "UPDATE goals SET x = 1"\n'})
    code, out = _check("one_writer", tmp_path)
    assert code == 0 and "4 file(s) scanned, 0 finding(s)" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("text", ["import sqlalchemy.orm", "from sqlalchemy.orm import Session", "from sqlalchemy import orm",
                                  "import sqlalchemy.orm.session as s", "import sqlalchemy as sa\nsa.orm.Session()",
                                  "import importlib\nimportlib.import_module('sqlalchemy.orm')", "from sqlalchemy import *"])
@pytest.mark.parametrize("where", ["apps/api/src/a", "apps/workers/src/a", ORCH, PERSISTENCE])
def test_one_writer_the_orm_is_refused(tmp_path: Path, where: str, text: str) -> None:
    _tree(tmp_path, GOOD_WRITER | {f"{where}/x.py": text + "\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and f"FINDING {where}/x.py:" in out, out


@pytest.mark.S03_SEC_19
@pytest.mark.parametrize("sql", ["SELECT set_goal(1)", "select * from public.set_goal (1)", 'SELECT "set_goal"(1)', "CALL set_goal(1)",
                                 "CALL public.move_goal(1)", "SELECT 1, SET_GOAL(1)"])
def test_one_writer_a_function_of_a_migration_is_not_called_elsewhere(tmp_path: Path, sql: str) -> None:
    created = ("A = 'CREATE FUNCTION public.set_goal(x int) RETURNS int'\n"
               "B = 'create or replace procedure \"move_goal\"(x int)'\n")
    tree = GOOD_WRITER | {f"{PERSISTENCE}/migrations/versions/0004.py": created}
    _tree(tmp_path, tree)
    assert _check("one_writer", tmp_path)[0] == 0
    _tree(tmp_path, {"apps/api/src/a/x.py": f"A = {sql!r}\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "FINDING apps/api/src/a/x.py:1: calls" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_func_call_and_a_hidden_function_name_fail(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_WRITER | {f"{PERSISTENCE}/migrations/versions/0004.py": "A = 'CREATE FUNCTION set_goal()'\n",
                                   "apps/api/src/a/x.py": "from sqlalchemy import func\nfunc.set_goal(1)\n"})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "FINDING apps/api/src/a/x.py:2: calls set_goal" in out, out
    _tree(tmp_path, {f"{PERSISTENCE}/migrations/versions/0004.py": "A = f'CREATE FUNCTION {name}()'\n",
                     "apps/api/src/a/x.py": ""})
    code, out = _check("one_writer", tmp_path)
    assert code == 1 and "0004.py:1: creates a function whose name is filled in later" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_before_t3_tolerates_only_the_known_findings(tmp_path: Path) -> None:
    store = "apps/api/src/revenueos_api/store.py"
    old = {k: v for k, v in GOOD_WRITER.items() if not k.endswith("goal_writes.py")} | {store: 'A = "UPDATE goals SET x = 1"\n'}
    _tree(tmp_path, old)
    assert _check("one_writer", tmp_path)[0] == 1
    code, out = _check("one_writer", tmp_path, "--before-t3")
    assert code == 0 and "TOLERATED" in out and "FINDING" not in out, out
    # The module under another name is a second writer; so is anything new.
    for name in (f"{PERSISTENCE}/goal_store.py", f"{ORCH}/x.py", "apps/api/src/revenueos_api/store_py.py"):
        _tree(tmp_path, {name: 'A = "UPDATE goals SET x = 1"\n'})
        code, out = _check("one_writer", tmp_path, "--before-t3")
        assert code == 1 and f"FINDING {name}:1:" in out and "1 finding(s)" in out, out
        (tmp_path / name).unlink()
    _tree(tmp_path, {f"{PERSISTENCE}/goal_writes.py": GOOD_WRITER[f"{PERSISTENCE}/goal_writes.py"]})
    code, out = _check("one_writer", tmp_path, "--before-t3")
    assert code == 2 and "remove BEFORE_T3" in out, out


@pytest.mark.S03_SEC_19
def test_one_writer_always_runs_in_ci_and_strictly_once_the_module_exists() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    step = ci.partition("- name: One writer of goal state and events (S03-SEC-19)\n")[2].partition("\n\n")[0]
    assert "run: make scan-one-writer" in step
    assert "if:" not in step and "continue-on-error" not in step, "the step always runs, and its result counts"
    if (REPO / PERSISTENCE / "goal_writes.py").exists():
        assert "BEFORE_T3" not in ci, "goal_writes.py exists: delete BEFORE_T3=1 in ci.yml"


# ---- the states that the code writes (S03-SEC-18) --------------------------------------------------------------------
# S03 design section 5 and D-57; S04 design section 2 adds three. Nothing writes ``completed`` yet.
WRITTEN = {"accepted", "planning", "running", "blocked", "paused_budget", "paused", "cancelled", "failed"}
# The transitions of the workflow and where each goes, by hand (S04 design section 12)
SYSTEM = {"goal.planning_started": "planning", "goal.plan_accepted": "running", "goal.blocked": "blocked", "goal.budget_paused": "paused_budget",
          "goal.budget_expired": "cancelled", "goal.failed": "failed"}


def _calls(name: str) -> list[tuple[str, ast.Call]]:
    """(file, call) of every call of this name in the sources of the members."""
    found = []
    for path in sorted([*REPO.glob("apps/*/src/**/*.py"), *REPO.glob("packages/*/src/**/*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and name in (getattr(node.func, "id", ""), getattr(node.func, "attr", "")):
                found.append((path.relative_to(REPO).as_posix(), node))
    return found


@pytest.mark.S03_SEC_18
def test_states_every_path_that_writes_a_status_is_one_of_three() -> None:
    """``check_one_writer.py`` shows that only the shared writer and the API's insert touch ``goals``. Here: who calls the writer,
    and with which status. A new caller, or a status from somewhere else, needs a new look at section 5 of the design."""
    target = {path: ast.unparse(next(k.value for k in call.keywords if k.arg == "to_status")) for path, call in _calls("change_status")}
    assert len(_calls("change_status")) == 2 and target == {
        "apps/api/src/revenueos_api/store.py": "decision.to_status.value", f"{ORCH}/activities.py": "change.to_status.value"}
    made = [(ast.literal_eval(call.args[1]), ast.unparse(call.args[2])) for _, call in _calls("_Transition")]
    assert sorted(made) == sorted((event, f"GoalStatus.{status.upper()}") for event, status in SYSTEM.items())
    [decide] = _calls("decide_goal_command")
    assert decide[0] == "apps/api/src/revenueos_api/store.py"
    inserts = [m for p in sorted([*REPO.glob("apps/*/src/**/*.py"), *REPO.glob("packages/*/src/**/*.py")])
               for m in re.findall(r"INSERT INTO goals \([^)]*\)\s*VALUES \(([^)]*)\)", p.read_text(encoding="utf-8"))]
    assert [i.split(",")[2].strip() for i in inserts] == ["'accepted'"], inserts


@pytest.mark.S03_SEC_18
def test_states_that_a_goal_can_reach() -> None:
    """From ``accepted``, with every command and every system transition, again and again: exactly the states above."""
    from revenueos_contracts import GoalCommand, GoalStatus, decide_goal_command, system_event_allowed_from

    now = datetime(2026, 1, 1, tzinfo=UTC)
    seen, new = set(), {(GoalStatus.ACCEPTED, None)}
    while new:
        status, interrupted = new.pop()
        seen.add((status, interrupted))
        after = {(GoalStatus(to), status if to in ("blocked", "paused_budget") else None) for event, to in SYSTEM.items()
                 if system_event_allowed_from(event, status)}
        for command in GoalCommand:
            d = decide_goal_command(command, expected_row_version=1, status=status, row_version=1, interrupted_status=interrupted,
                                    status_entered_at=now, db_now=now, budget_remaining_minor=410)
            if d.to_status is not None:
                after.add((d.to_status, d.interrupted_status if d.to_status != status else interrupted))
        new |= after - seen
    assert {s.value for s, _ in seen} == WRITTEN
    assert {(s.value, i.value) for s, i in seen if i} == {
        *(("paused", before) for before in ("accepted", "planning", "running", "blocked")),
        *((stop, before) for stop in ("blocked", "paused_budget") for before in ("planning", "running"))}


# ---- histories -----------------------------------------------------------------------------------------------------
HISTORIES = "packages/orchestrator/tests/histories"
CASE = f"{HISTORIES}/0.5.0/normal.json"
STICKY = {"kind": "TASK_QUEUE_KIND_STICKY", "normalName": "goal_control"}


def _history(**attributes: object) -> str:
    good = {"identity": "revenueos-workflow-worker", "taskQueue": STICKY | {"name": "revenueos-workflow-worker-" + "0a" * 16}}
    return json.dumps({"events": [{"eventId": "1", "someEventAttributes": good | attributes}]})


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository whose base branch ``main`` holds one history."""
    _tree(tmp_path, {CASE: _history(), f"{ORCH}/goal_workflow.py": "from temporalio import workflow\n"})
    for args in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-q", "-m", "base"], ["checkout", "-q", "-b", "work"]):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args], check=True)
    return tmp_path


def _histories(root: Path) -> tuple[int, str]:
    return _check("history_files", root, "--base-ref", "main", "--require-base")


@pytest.mark.S03_SEC_24
def test_history_a_new_file_beside_an_unchanged_one_passes(repo: Path) -> None:
    _tree(repo, {f"{HISTORIES}/0.5.0/cancel.json": _history()})
    code, out = _histories(repo)
    assert code == 0 and "compared with the base" in out and "2 file(s), 0 finding(s)" in out, out


@pytest.mark.S03_SEC_24
@pytest.mark.parametrize("how", ["changed", "removed", "renamed", "all-removed", "linked"])
def test_history_a_recorded_file_is_never_changed_or_removed(repo: Path, how: str) -> None:
    case = repo / CASE
    if how == "changed":
        case.write_text(_history() + "\n", encoding="utf-8")
    elif how == "renamed":
        case.rename(case.with_name("other.json"))
    elif how == "all-removed":
        shutil.rmtree(repo / HISTORIES)
    else:
        case.unlink()
        if how == "linked":
            _tree(repo, {"elsewhere.json": _history()})
            case.symlink_to(repo / "elsewhere.json")
    code, out = _histories(repo)
    assert code == (2 if how in {"removed", "all-removed", "linked"} else 1), out
    assert f"FINDING {CASE}: a recorded history was {'changed' if how == 'changed' else 'removed'}" in out, out


@pytest.mark.S03_SEC_24
@pytest.mark.S03_SEC_48
@pytest.mark.parametrize(
    "bad",
    [
        {"identity": "4711@owners-laptop"}, {"identity": "owners-laptop"}, {"identity": "revenueos-other"}, {"identity": ""},
        {"taskQueue": STICKY | {"name": "4711@owners-laptop-" + "0a" * 16}},
        {"taskQueue": STICKY | {"name": "owners-laptop-" + "0a" * 16}},
        {"lastFailure": {"message": "worker 4711@owners-laptop"}},
        {"lastFailure": {"stackTrace": '  File "/home/owner/crm/packages/x.py", line 1'}},
        {"input": {"payloads": [{"data": base64.b64encode(b'"4711@owners-laptop"').decode()}]}},
        # Section 7 of the S03 security review: failure messages repeat connection errors.
        {"lastFailure": {"message": "cannot connect to postgresql://owner:example-4711@db:5432/x"}},
        {"lastFailure": {"message": "redis://:example-4711@db"}},
        {"input": {"payloads": [{"data": base64.b64encode(b'"postgresql+psycopg://owner:example-4711@db/x"').decode()}]}},
        {"input": {"payloads": [{"data": base64.b64encode(b'{"a":["https:\\/\\/owner\\u003a4711@db"]}').decode()}]}},
        *({key: value} for key in ("memo", "searchAttributes", "header")
          for value in ({"fields": {"owner": {"data": "NDcxMQ=="}}}, {"fields": {"owner": {}}}, {"indexedFields": {"owner": {}}})),
        {"startChild": {"search_attributes": {"owner": 1}}},
        {"upsertedMemo": {"fields": {"owner": {}}}},
    ],
    ids=["pid-at-host", "host", "unknown-name", "empty", "sticky-pid", "sticky-host", "text", "home-folder", "payload",
         "url", "url-no-user", "url-payload", "url-escaped", *(f"{k}-{n}" for k in ("memo", "search", "header") for n in "123"),
         "snake-case", "upserted-memo"],
)
def test_history_that_names_a_computer_fails_without_repeating_the_name(repo: Path, bad: dict) -> None:
    _tree(repo, {f"{HISTORIES}/0.5.0/new.json": _history(**bad)})
    code, out = _histories(repo)
    assert code == 1 and f"FINDING {HISTORIES}/0.5.0/new.json: events" in out.replace(": .events", ": events"), out
    assert "owner" not in out and "4711" not in out, out


@pytest.mark.S03_SEC_24
def test_history_with_plain_urls_and_empty_context_passes(repo: Path) -> None:
    fine = {"header": {}, "memo": {"fields": {}}, "searchAttributes": {"indexedFields": {}},
            "lastFailure": {"message": "cannot connect to postgresql://db:5432/x, see https://example.invalid/a?b=c"}}
    _tree(repo, {f"{HISTORIES}/0.5.0/new.json": _history(**fine)})
    code, out = _histories(repo)
    assert code == 0, out


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _patches(data: str) -> dict:
    """What the SDK writes for ``workflow.patched``, as recorded from the real server 1.10.2."""
    return {"metadata": {"type": _b64("KeywordList"), "encoding": _b64("json/plain")}, "data": _b64(data)}


PATCHED_CODE = {
    f"{ORCH}/goal_workflow.py": """from temporalio import workflow
if workflow.patched("sleep_first"):
    pass
if workflow.patched("order_2"):
    pass
other.patch("only_mentioned")
# workflow.patched("in_a_comment")
"""
}


@pytest.mark.S03_SEC_24
@pytest.mark.parametrize("names", ['["sleep_first"]', '["order_2","sleep_first"]'])
def test_history_the_patch_names_of_the_code_pass(repo: Path, names: str) -> None:
    attributes = {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": _patches(names)}}}
    _tree(repo, PATCHED_CODE | {f"{HISTORIES}/0.5.0/new.json": _history(**attributes)})
    code, out = _histories(repo)
    assert code == 0, out


GOOD_PATCH = _patches('["sleep_first"]')
BAD_PATCHES: dict[str, dict] = {
    "other-name": {"searchAttributes": {"indexedFields": {"Owner": GOOD_PATCH}}},
    "one-more-name": {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": GOOD_PATCH, "Owner": GOOD_PATCH}}},
    "other-case": {"searchAttributes": {"indexedFields": {"temporalChangeVersion": GOOD_PATCH}}},
    "one-more-key": {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": GOOD_PATCH}, "x": 1}},
    "in-the-memo": {"memo": {"fields": {"TemporalChangeVersion": GOOD_PATCH}}},
    "in-the-memo-as-index": {"memo": {"indexedFields": {"TemporalChangeVersion": GOOD_PATCH}}},
    "in-a-header": {"header": {"indexedFields": {"TemporalChangeVersion": GOOD_PATCH}}},
    **{
        f"value-{n}": {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": value}}}
        for n, value in enumerate([
            *map(_patches, ['["not_in_the_code"]', '["only_mentioned"]', '["in_a_comment"]', '["sleep_first","not_in_the_code"]',
                            '["sleep_first-1"]', '["Sleep_first"]', '["owner@4711"]', '["sleep_first\\n"]', "[]", '"sleep_first"',
                            '{"sleep_first": 1}', "[1]", "[null]", '[["sleep_first"]]', "4711", "{"]),
            GOOD_PATCH | {"data": "%%"}, GOOD_PATCH | {"data": 1}, GOOD_PATCH | {"data": None}, GOOD_PATCH | {"more": 1},
            GOOD_PATCH | {"metadata": {"type": _b64("Text"), "encoding": _b64("json/plain")}},
            GOOD_PATCH | {"metadata": {"type": _b64("KeywordList"), "encoding": _b64("json/plain"), "owner": "NDcxMQ=="}},
            {}, None, "sleep_first", ["sleep_first"],
        ])
    },
}  # fmt: skip


@pytest.mark.S03_SEC_24
@pytest.mark.parametrize("bad", BAD_PATCHES.values(), ids=BAD_PATCHES)
def test_history_every_other_search_attribute_or_value_fails(repo: Path, bad: dict) -> None:
    _tree(repo, PATCHED_CODE | {f"{HISTORIES}/0.5.0/new.json": _history(**bad)})
    code, out = _histories(repo)
    assert code == 1 and "(SR-120)" in out and "owner" not in out.lower() and "4711" not in out, out


@pytest.mark.S03_SEC_24
@pytest.mark.parametrize("name", ["sleep-first", "Upper", "owner@4711", "2nd", "a" * 65, "_a"])
def test_history_a_patch_name_of_another_form_fails_even_if_the_code_has_it(repo: Path, name: str) -> None:
    attributes = {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": _patches(json.dumps([name]))}}}
    code_of_it = {f"{ORCH}/goal_workflow.py": f"from temporalio import workflow\nworkflow.patched({name!r})\n"}
    _tree(repo, code_of_it | {f"{HISTORIES}/0.5.0/new.json": _history(**attributes)})
    code, out = _histories(repo)
    assert code == 1 and "(SR-120)" in out and "4711" not in out, out


# S04: the workflow asks for a patch of its own in every turn, so the name is made in the code and holds the number of the turn. Allowed
# is exactly ``^s04-plan-[0-9]{1,4}$`` (S04 security review 2.3, S04-SEC-05), and the agent worker is one more fixed identity.
S04_CODE = {
    f"{ORCH}/goal_workflow.py": """from typing import Final
from temporalio import workflow
PATCH: Final = "s04-plan-"
class W:
    def turn(self):
        self._s04 = workflow.patched(f"{PATCH}{self._turns}")
"""
}


def _with_patches(*names: str) -> dict:
    return {"searchAttributes": {"indexedFields": {"TemporalChangeVersion": _patches(json.dumps(names))}}}


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("names", [["s04-plan-1"], ["s04-plan-1", "s04-plan-2"], ["s04-plan-9999"]], ids=str)
def test_history_the_patches_of_the_s04_turns_pass(repo: Path, names: list[str]) -> None:
    _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/new.json": _history(identity="revenueos-agent-worker", **_with_patches(*names))})
    code, out = _histories(repo)
    assert code == 0, out


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("name", ["s04-plan-", "s04-plan-12345", "s04-plan-1x", "s04-plan-x1", "s04-plan--1", "s04-plan-1.5", "s04-plan-\u0661",
                                  "s04-plan-1\n", " s04-plan-1", "xs04-plan-1", "S04-plan-1", "s04_plan_1", "s04-other-1", "s05-plan-1",
                                  "s04-plan-1 owner", "sleep_first"], ids=ascii)
def test_history_another_patch_name_than_those_of_the_turns_fails(repo: Path, name: str) -> None:
    """Alone, and behind a name that is allowed."""
    for case, names in {"alone": [name], "second": ["s04-plan-1", name]}.items():
        _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/{case}.json": _history(**_with_patches(*names))})
    code, out = _histories(repo)
    for case in ("alone", "second"):
        assert f"FINDING {HISTORIES}/0.6.0/{case}.json: " in out, out
    assert code == 1 and out.count("(SR-120)") == 2 and "owner" not in out, out


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("line", ['"sleep_first"', '"s04-plan-x"', 'f"{PATCH}{self._turns}"', 'f"s05-plan-{self._turns}"'])
def test_history_a_patch_of_a_turn_needs_its_line_in_the_code(repo: Path, line: str) -> None:
    """Code without that patch, or with another prefix (here ``PATCH`` is another text), does not allow the names."""
    text = S04_CODE[f"{ORCH}/goal_workflow.py"].replace('"s04-plan-"', '"other-"').replace('f"{PATCH}{self._turns}"', line)
    _tree(repo, {f"{ORCH}/goal_workflow.py": text, f"{HISTORIES}/0.6.0/new.json": _history(**_with_patches("s04-plan-1"))})
    code, out = _histories(repo)
    assert code == 1 and out.count("FINDING") == 1 and f"FINDING {HISTORIES}/0.6.0/new.json: " in out and "(SR-120)" in out, out


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("name", ["revenueos-agent-worker-x", "revenueos-agent-worker ", "revenueos-agent", "agent-worker", "Revenueos-agent-worker"])
def test_history_a_name_like_the_agent_worker_fails(repo: Path, name: str) -> None:
    _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/new.json": _history(identity=name)})
    code, out = _histories(repo)
    assert code == 1 and "(SR-119)" in out, out


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("change", [_with_patches("s04-plan-1"), {"identity": "revenueos-agent-worker"}], ids=["patch", "identity"])
def test_history_what_s04_allows_does_not_let_a_recorded_one_change(repo: Path, change: dict) -> None:
    _tree(repo, S04_CODE | {CASE: _history(**change)})
    code, out = _histories(repo)
    assert code == 1 and f"FINDING {CASE}: a recorded history was changed" in out, out


# ``workflow.patched`` also writes a marker into the history, and it is the only marker that may be in one. As recorded from a real run.
def _marker(data: str = '{"id":"s04-plan-1","deprecated":false}', **attributes: object) -> dict:
    payload = {"metadata": {"encoding": _b64("json/plain")}, "data": _b64(data)}
    return {"eventId": "5", "eventType": "EVENT_TYPE_MARKER_RECORDED", "markerRecordedEventAttributes": {
        "markerName": "core_patch", "details": {"patch-data": {"payloads": [payload]}}, "workflowTaskCompletedEventId": "4"} | attributes}


def _marker_payloads(*payloads: object) -> dict:
    return _marker(details={"patch-data": {"payloads": list(payloads)}})


GOOD_PAYLOAD = _marker()["markerRecordedEventAttributes"]["details"]["patch-data"]["payloads"][0]
GOOD_ATTRIBUTES = _marker()["markerRecordedEventAttributes"]
BAD_MARKERS: dict[str, dict] = {
    **{f"text-{n}": _marker(text) for n, text in enumerate([
        '{"id":"s04-plan-","deprecated":false}', '{"id":"s04-plan-12345","deprecated":false}', '{"id":"s04-plan-1\\n","deprecated":false}',
        '{"id":"s05-plan-1","deprecated":false}', '{"id":"sleep_first","deprecated":false}', '{"id":1,"deprecated":false}', '{"deprecated":false}',
        '{"id":"s04-plan-1","deprecated":true}', '{"id":"s04-plan-1","deprecated":0}', '{"id":"s04-plan-1"}',
        '{"id":"s04-plan-1","deprecated":false,"by":"owner"}', '{"id":"owner","id":"s04-plan-1","deprecated":false}',
        '["s04-plan-1"]', '"s04-plan-1"', "", "{",
    ])},
    **{f"name-{name or 'empty'}": _marker(markerName=name) for name in ("core_local_activity", "Core_patch", "core_patch ", "")},
    "not-base64": _marker_payloads(GOOD_PAYLOAD | {"data": "%%"}),
    "two-payloads": _marker_payloads(GOOD_PAYLOAD, GOOD_PAYLOAD),
    "no-payload": _marker_payloads(),
    "key-in-the-payload": _marker_payloads(GOOD_PAYLOAD | {"by": "owner"}),
    "key-in-the-metadata": _marker_payloads(GOOD_PAYLOAD | {"metadata": GOOD_PAYLOAD["metadata"] | {"by": "NDcxMQ=="}}),
    "other-encoding": _marker_payloads(GOOD_PAYLOAD | {"metadata": {"encoding": _b64("binary/plain")}}),
    "key-beside-the-payloads": _marker(details={"patch-data": {"payloads": [GOOD_PAYLOAD], "by": 1}}),
    "key-in-the-details": _marker(details=GOOD_ATTRIBUTES["details"] | {"note": {"payloads": [GOOD_PAYLOAD]}}),
    "no-details": _marker(details={}),
    "key-in-the-attributes": _marker(note="owner"),
    "failure": _marker(failure={"message": "owner"}),
    "header": _marker(header={"fields": {"note": GOOD_PAYLOAD}}),
    "task-as-word": _marker(workflowTaskCompletedEventId="owner"),
    "task-as-number": _marker(workflowTaskCompletedEventId=4),
    "no-attributes": {"eventId": "5", "eventType": "EVENT_TYPE_MARKER_RECORDED"},
    "snake-case": {"eventId": "5", "event_type": "EVENT_TYPE_MARKER_RECORDED", "marker_recorded_event_attributes": GOOD_ATTRIBUTES},
    "snake-case-beside": _marker() | {"marker_recorded_event_attributes": GOOD_ATTRIBUTES},
    "name-somewhere-else": {"eventId": "5", "someEventAttributes": {"markerName": "core_patch"}},
}


def _with_event(event: dict) -> str:
    history = json.loads(_history())
    history["events"].append(event)
    return json.dumps(history)


@pytest.mark.S04_SEC_05
def test_history_the_marker_of_a_patch_passes(repo: Path) -> None:
    _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/new.json": _with_event(_marker()),
                            f"{HISTORIES}/0.6.0/last.json": _with_event(_marker('{"id":"s04-plan-9999","deprecated":false}'))})
    code, out = _histories(repo)
    assert code == 0, out


@pytest.mark.S04_SEC_05
@pytest.mark.parametrize("bad", BAD_MARKERS.values(), ids=BAD_MARKERS)
def test_history_every_other_marker_fails(repo: Path, bad: dict) -> None:
    _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/new.json": _with_event(bad)})
    code, out = _histories(repo)
    assert code == 1 and "a marker that is not the one of a patch of ours" in out and "owner" not in out and "4711" not in out, out


@pytest.mark.S04_SEC_05
def test_history_the_marker_needs_its_line_in_the_code(repo: Path) -> None:
    _tree(repo, {f"{HISTORIES}/0.6.0/new.json": _with_event(_marker())})
    code, out = _histories(repo)
    assert code == 1 and "a marker that is not the one of a patch of ours" in out, out


@pytest.mark.S04_SEC_05
def test_history_the_agent_worker_has_no_sticky_queue(repo: Path) -> None:
    """It runs no workflow, so such a queue would mean that it has taken a workflow task."""
    _tree(repo, S04_CODE | {f"{HISTORIES}/0.6.0/new.json": _history(taskQueue=STICKY | {"name": "revenueos-agent-worker-" + "0a" * 16})})
    code, out = _histories(repo)
    assert code == 1 and "a sticky task queue" in out, out


@pytest.mark.S03_SEC_24
@pytest.mark.parametrize("path,text", [("0.5.0/x.json", "{"), ("0.5.0/x.json", '{"events": []}'), ("x.json", _history()),
                                       ("0.5.0/x.txt", _history())])
def test_history_with_a_wrong_shape_fails(repo: Path, path: str, text: str) -> None:
    _tree(repo, {f"{HISTORIES}/{path}": text})
    code, out = _histories(repo)
    assert code == 1 and f"FINDING {HISTORIES}/{path}:" in out, out


@pytest.mark.S03_SEC_24
def test_history_missing_base_or_no_history_at_all_is_no_pass(tmp_path: Path, repo: Path) -> None:
    assert _check("history_files", repo, "--base-ref", "nowhere", "--require-base")[0] == 2
    code, out = _check("history_files", repo, "--base-ref", "nowhere")
    assert code == 0 and "SKIPPED, not passed" in out, out
    subprocess.run(["git", "-C", str(repo), "branch", "-q", "-f", "main", "work"], check=True)
    subprocess.run(["git", "-C", str(repo), "update-ref", "-d", "HEAD"], check=True)
    shutil.rmtree(repo / HISTORIES)
    code, out = _check("history_files", repo, "--base-ref", "nowhere")
    assert code == 2 and "workflow code but no recorded history" in out, out


# ---- published ports -----------------------------------------------------------------------------------------------
@pytest.mark.S03_SEC_50
@pytest.mark.parametrize(
    "name,old,new,why",
    [
        ("docker-compose.yml", "start-dev, --headless,", "start-dev,", "runs with its UI"),
        ("docker-compose.yml", ':-57233}:7233"\n    volumes', ':-57233}:7233"\n      - "127.0.0.1:58233:8233"\n    volumes', "port 8233 is published"),
        ("docker-compose.yml", '"127.0.0.1:${TEMPORAL_HOST_PORT:-57233}:7233"\n    volumes', '"57233:7233"\n    volumes', "beyond 127.0.0.1"),
        ("docker-compose.yml", "127.0.0.1:${TEMPORAL_UI_HOST_PORT", "0.0.0.0:${TEMPORAL_UI_HOST_PORT", "port 8233 is published beyond"),
        ("docker-compose.yml", "temporal:1.10.2@sha256:ab03d4a30532dab7c630599232e4c85b860e8bc874e0d3cb839855d7c373ac00", "temporal:1.10.2", "not pinned by digest"),
        ("docker-compose.gate.yml", "    volumes: !reset []\n    tmpfs:\n      - /home/temporal:rw,size=256m,uid=1000,gid=1000,mode=0700\n", "",
         "mounts a named volume"),
        ("docker-compose.gate.yml", "  temporal-ui: !reset null\n", "", "gate stack, profile workflow-ui"),
        ("docker-compose.gate.yml", ":-27234}", f":-{32768 + 24466}}}", "may be taken by an outgoing connection"),
        (".env.example", "GATE_PG_PORT=25433", f"GATE_PG_PORT={32768 + 22665}", "gate stack, profile none: service postgres: port"),
        ("", "", "", ""),
    ],
    ids=["ui-on", "ui-port", "grpc-everywhere", "ui-everywhere", "no-digest", "gate-volume", "gate-ui", "gate-default-in-the-range",
         "gate-value-in-the-range", "unchanged"],
)
def test_compose_ports_each_rule_can_fail(tmp_path: Path, name: str, old: str, new: str, why: str) -> None:
    """N3-30. Needs the docker command with compose, but no daemon."""
    local = tmp_path / "infra" / "local"
    local.mkdir(parents=True)
    for f in ("docker-compose.yml", "docker-compose.gate.yml", ".env.example"):
        shutil.copy(REPO / "infra" / "local" / f, local / f)
    if name:
        text = (local / name).read_text(encoding="utf-8")
        assert text.count(old) == 1, "the compose file has changed: update this case"
        (local / name).write_text(text.replace(old, new), encoding="utf-8")
    code, out = _check("compose_ports", tmp_path)
    assert (code == 1 and why in out) if name else (code == 0 and "0 finding(s)" in out), out


# ---- outbound clients ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("member", ["apps/api", "apps/workers", "packages/agents", "packages/contracts", "packages/orchestrator",
                                    "packages/persistence", "packages/policy", "packages/usage"])
def test_no_outbound_scans_the_source_of_every_member(tmp_path: Path, member: str) -> None:
    _tree(tmp_path, {"apps/api/src/a/ok.py": "", f"{member}/src/a/x.py": "import httpx\n"})
    code, out = _check("no_outbound", tmp_path)
    assert code == 1 and f"{member}/src/a/x.py:1: outbound client import 'httpx'" in out, out


def test_no_outbound_default_targets_name_every_member() -> None:
    members = {p.parent.relative_to(REPO).as_posix() for top in ("apps", "packages") for p in (REPO / top).glob("*/src")}
    text = (HERE / "check_no_outbound.py").read_text(encoding="utf-8").partition("DEFAULT_TARGETS = (")[2].partition(")")[0]
    assert members == {t.strip().strip('"').removesuffix("/src") for t in text.split(",") if t.strip()}


# ---- make worker ---------------------------------------------------------------------------------------------------
STUB_RUN = """#!/usr/bin/env bash
if [[ "$1" == compose ]]; then case "$2" in ps) echo postgres ;; port) echo "${STUB_PORT:-127.0.0.1:1}" ;; esac; exit 0; fi
if [[ "$1" == check-folder ]]; then echo checked >>folder; exit "${STUB_FOLDER:-0}"; fi
all="$*"
while (($#)) && [[ "$1" != env && "$1" != venv/python ]]; do [[ "$1" != --dsns ]] || export STUB_DSNS="$2"; shift; done
(($#)) || { echo "the stand-in for run-with-env.sh does not know: $all" >&2; exit 64; }
exec "$@"
"""
STUB_COMMAND = """#!/usr/bin/env bash
name="$(basename "$0")"
trap 'trap "" TERM; echo "$name" >>stopped; exit 0' TERM  # ``stop_all`` can run twice
echo "$name $STUB_DSNS $REVENUEOS_TEMPORAL_ADDRESS" >>started
echo $$ >>pids
for _ in $(seq 1 300); do [[ ! -e "die-$name" ]] || exit 7; sleep 0.1; done
"""
WANT = ["revenueos-activity-worker app 127.0.0.1:1", "revenueos-agent-worker agent 127.0.0.1:1", "revenueos-monitor monitor 127.0.0.1:1",
        "revenueos-relay relay,app 127.0.0.1:1", "revenueos-workflow-worker none 127.0.0.1:1"]


def _end_group(process: subprocess.Popen) -> None:
    """Nothing that a target has started may outlive its test: the whole session gets SIGKILL, also after a timeout."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _run_make(command: list[str], cwd: Path, env: dict[str, str], seconds: float = 30) -> subprocess.CompletedProcess:
    process = subprocess.Popen(command, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = process.communicate(timeout=seconds)
    finally:
        _end_group(process)
    return subprocess.CompletedProcess(command, process.returncode, out, err)


def _worker_tree(root: Path) -> list[str]:
    _tree(root, {"infra/local/.env": "", "run": STUB_RUN, "bin/docker": "#!/bin/sh\n",
                 "venv/python": '#!/bin/sh\necho "$STUB_DSNS" >>asked; [ "$STUB_DSNS" != app ] || exit "${STUB_RIGHTS:-0}"; exit "${STUB_ROLE:-0}"\n',
                 **{f"venv/{w.split()[0]}": STUB_COMMAND for w in WANT}})
    for f in ("run", "bin/docker", *(f"venv/{p.name}" for p in (root / "venv").iterdir())):
        (root / f).chmod(0o755)
    return ["make", "-s", "-f", str(REPO / "Makefile"), "worker", "RUN=./run", "VENV=venv"]


@pytest.mark.parametrize("address", ["0.0.0.0:7233", "localhost:7233", "http://127.0.0.1:7233", "127.0.0.1", "127.0.0.1:0", ":0",
                                     "10.0.0.5:7233", "127.0.0.1:7233/x", "[::1]:7233"])
def test_make_worker_passes_no_address_beyond_loopback(tmp_path: Path, address: str) -> None:
    command = _worker_tree(tmp_path)
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "STUB_PORT": address}
    r = _run_make(command, tmp_path, env)
    assert r.returncode != 0 and "is not running" in r.stderr and not (tmp_path / "started").exists(), r.stdout + r.stderr


def test_make_worker_starts_nothing_before_the_agent_role_is_there(tmp_path: Path) -> None:
    """D-61: before the owner's approval the login does not work. Then all five are missing, not only the one that needs it."""
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "STUB_ROLE": "1"}
    r = _run_make(_worker_tree(tmp_path), tmp_path, env)
    assert r.returncode == 2 and "STOPPED, nothing was started" in r.stderr and "docs/runbooks/S04_LOCAL_UPGRADE.md" in r.stderr, r.stdout + r.stderr
    assert (REPO / "docs/runbooks/S04_LOCAL_UPGRADE.md").is_file()
    assert (tmp_path / "asked").read_text() == "agent\n" and not (tmp_path / "started").exists()


@pytest.mark.parametrize("rights", ["1", "2"], ids=["missing", "no-answer"])
def test_make_worker_starts_nothing_before_the_rights_to_advisory_locks_are_there(tmp_path: Path, rights: str) -> None:
    """SR-153: every program would refuse by itself. Better one clear line, and nothing half started."""
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "STUB_RIGHTS": rights}
    r = _run_make(_worker_tree(tmp_path), tmp_path, env)
    assert r.returncode == 2 and "make worker: STOPPED, nothing was changed or started" in r.stderr, r.stdout + r.stderr
    assert (tmp_path / "asked").read_text() == "agent\napp\n" and not (tmp_path / "started").exists()


def test_make_worker_starts_nothing_on_the_stack_of_another_folder(tmp_path: Path) -> None:
    """SR-150: the check comes before the first question to the database, and its refusal ends the target."""
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "STUB_FOLDER": "2"}
    r = _run_make(_worker_tree(tmp_path), tmp_path, env)
    assert r.returncode != 0 and (tmp_path / "folder").read_text() == "checked\n", r.stdout + r.stderr
    assert not (tmp_path / "asked").exists() and not (tmp_path / "started").exists()


def test_a_stand_in_that_does_not_know_a_command_ends(tmp_path: Path) -> None:
    """It once looked for ``env`` for ever when a target got a new command, and its processes outlived the test."""
    _worker_tree(tmp_path)
    r = _run_make(["./run", "something-new"], tmp_path, {"PATH": os.environ["PATH"]}, 5)
    assert r.returncode == 64 and "does not know: something-new" in r.stderr
    with pytest.raises(subprocess.TimeoutExpired):
        _run_make(["bash", "-c", "sleep 60 & echo $! >child; wait"], tmp_path, {"PATH": os.environ["PATH"]}, 1)
    child, deadline = [(tmp_path / "child").read_text().strip()], time.monotonic() + 5  # killed, but it may take a moment to be gone
    while _alive(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(child), "a child outlived the timeout"


@pytest.mark.parametrize("end", ["asked", "one-dies", "make-killed"])
def test_make_worker_runs_five_processes_with_their_own_urls_and_stops_them_together(tmp_path: Path, end: str) -> None:
    command = _worker_tree(tmp_path)
    # An address in the caller's shell must not win over the one of the stack.
    process = subprocess.Popen(command, cwd=tmp_path, text=True,
                               env={"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "REVENUEOS_TEMPORAL_ADDRESS": "example.invalid:7233"},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)

    def lines(name: str) -> list[str]:
        f = tmp_path / name
        return sorted(f.read_text().splitlines()) if f.is_file() else []

    try:
        deadline = time.monotonic() + 20
        while len(lines("pids")) < len(WANT) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert lines("started") == WANT
        if end == "asked":  # as Ctrl-C does: the whole foreground group
            os.killpg(process.pid, signal.SIGINT)
        elif end == "one-dies":
            (tmp_path / "die-revenueos-monitor").touch()
        else:
            _kill_recipe_shell(process.pid)
        out, _ = process.communicate(timeout=30)
        names = [w.split()[0] for w in WANT]
        if end == "one-dies":
            names.remove("revenueos-monitor")
            assert process.returncode != 0 and "FAILED: a process ended by itself (exit 7" in out, out
        deadline = time.monotonic() + 10
        while (lines("stopped") != names or _alive(lines("pids"))) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert lines("stopped") == names, out
        assert not _alive(lines("pids"))
    finally:
        _end_group(process)


def _alive(pids: list[str]) -> list[str]:
    """A zombie has ended; only its parent has not collected it yet."""
    alive = []
    for pid in pids:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
        except (FileNotFoundError, ProcessLookupError):
            continue
        if state != "Z":
            alive.append(pid)
    return alive


def _kill_recipe_shell(make_pid: int) -> None:
    """kill -9 of the shell that ``make`` started: the five processes must not go on without it."""
    children = Path(f"/proc/{make_pid}/task/{make_pid}/children").read_text().split()
    assert len(children) == 1
    os.kill(int(children[0]), signal.SIGKILL)


# ---- the operator steps for the monitor role (D-53) and the agent role (D-61), S03- and S04-ratified section 2 -------
# On the owner's own database a person runs them, after the approval. Only disposable stacks run them by themselves.
COMMANDS = {s: f"infra/local/run-with-env.sh --stack local --dsns {s}-operator infra/local/{s}-operator.sh before-migration"
            for s in ("s03", "s04")}
# How the question "are the rights to advisory locks as reviewed?" ends (SR-153): 0 yes, 1 no, 2 no answer.
# What the question "are the roles there?" ends with -> the stages whose role is missing. 0 is "both are there".
MISSING = {4: ["s03"], 5: ["s04"], 6: ["s03", "s04"]}
STUB_OPERATOR_RUN = """#!/usr/bin/env bash
echo "$*" >>calls
case "$*" in
  "compose ps --status"*) echo postgres ;;
  "compose ps -q"*) echo 0123456789abcdef ;;
  "compose port temporal 7233") echo 127.0.0.1:1 ;;
  *" date "*) echo 2026-01-01T00:00:00.000Z ;;
  *'"lock-rights"'*) python3 -I -c 'import sys; compile(sys.argv[1], "Makefile", "exec")' "${@: -1}" || exit 9; exit "$STUB_RIGHTS" ;;
  *"venv/python -I -c"*) python3 -I -c 'import sys; compile(sys.argv[1], "Makefile", "exec")' "${@: -1}" || exit 9; exit "$STUB_ROLE" ;;
esac
"""
IN_ORDER = ["s02-operator.sh before-migration", "s03-operator.sh before-migration", "s04-operator.sh before-migration",
            "revenueos-migrate upgrade head",
            "s02-operator.sh after-migration", "s03-operator.sh after-migration", "s04-operator.sh after-migration"]


def _make(root: Path, *args: str, role: int, rights: int = 0) -> tuple[int, str, list[str]]:
    """Runs a target with a stand-in for run-with-env.sh. ``role``: what the question "are the roles there?" ends with."""
    _tree(root, {"infra/local/.env": "", "run": STUB_OPERATOR_RUN, "calls": "",
                 **dict.fromkeys(("bin/docker", "venv/python", "venv/pytest", "tests/.venv/bin/pytest", "tests/.venv/bin/python"),
                                 "#!/bin/sh\n")})
    for f in ("run", "bin/docker", "venv/python", "venv/pytest", "tests/.venv/bin/pytest", "tests/.venv/bin/python"):
        (root / f).chmod(0o755)
    env = {"PATH": f"{root / 'bin'}:{os.environ['PATH']}", "STUB_ROLE": str(role), "STUB_RIGHTS": str(rights)}
    r = _run_make(["make", "-s", "-f", str(REPO / "Makefile"), *args, "RUN=./run", "VENV=venv"], root, env, 60)
    return r.returncode, r.stdout + r.stderr, (root / "calls").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("args", [("migrate",), ("migrate", "DB=test"), ("migrate", "STACK=local"), ("test",)], ids=" ".join)
@pytest.mark.parametrize("role", [*MISSING, 1, 2, 3], ids=["no-monitor", "no-agent", "neither", "no-answer", "refused", "unknown"])
def test_local_stack_stops_before_it_changes_anything_if_a_role_is_not_there(
    tmp_path: Path, args: tuple[str, ...], role: int
) -> None:
    code, out, calls = _make(tmp_path, *args, role=role)
    assert code != 0 and "STOPPED, nothing was changed" in out, out
    for stage, command in COMMANDS.items():
        named = [command in out, f"{stage.upper()}-ratified.md section 2" in out]
        assert named == [stage in MISSING.get(role, [])] * 2, out
    assert role != 6 or out.index(COMMANDS["s03"]) < out.index(COMMANDS["s04"]), out
    assert not [c for c in calls if "operator" in c or "revenueos-migrate" in c or "pytest" in c], calls


@pytest.mark.parametrize("args", [("migrate",), ("migrate", "DB=test"), ("migrate", "STACK=local"), ("test",)], ids=" ".join)
@pytest.mark.parametrize("rights", [1, 2], ids=["missing", "no-answer"])
def test_local_stack_stops_before_it_changes_anything_if_the_rights_are_not_there(tmp_path: Path, args: tuple[str, ...], rights: int) -> None:
    """Both roles are there, but the step ``lock-rights`` has not run."""
    code, out, calls = _make(tmp_path, *args, role=0, rights=rights)
    assert code != 0 and "make: STOPPED, nothing was changed or started" in out, out
    assert sum('"lock-rights"' in c for c in calls) == 1, calls
    assert not [c for c in calls if "operator" in c or "revenueos-migrate" in c or "pytest" in c], calls


def test_the_question_names_each_missing_role() -> None:
    """The question itself, run with a stand-in for psycopg: which roles exist -> the exit code that the cases above use."""
    program = (REPO / "Makefile").read_text(encoding="utf-8").split("$(VENV)/python -I -c '", 1)[1].split("' || role_rc=", 1)[0]
    program = program.replace("import os, sys, psycopg\n", "import os, sys\n").replace("\n\t", "\n")
    both = {"revenueos_monitor", "revenueos_agent"}
    for there, code in ((both, 0), ({"revenueos_agent"}, 4), ({"revenueos_monitor"}, 5), (set(), 6)):
        rows = [(name,) for name in ("revenueos_app", *sorted(there))]
        stand_in = ("class psycopg:\n    connect = staticmethod(lambda *a, **k: psycopg)\n"
                    f"    execute = staticmethod(lambda q: {rows!r} if 'pg_roles' in q else None)\n")
        r = subprocess.run([sys.executable, "-I", "-c", stand_in + program], env={"REVENUEOS_APP_DATABASE_URL": "x"}, timeout=60,
                           capture_output=True, text=True)
        assert (r.returncode, r.stderr) == (code, ""), (there, r.stderr)


@pytest.mark.parametrize("args", [("migrate",), ("migrate", "DB=test"), ("test",)], ids=" ".join)
def test_local_stack_never_calls_the_s03_and_s04_operator_steps_itself(tmp_path: Path, args: tuple[str, ...]) -> None:
    _, out, calls = _make(tmp_path, *args, role=0)
    assert [c for c in calls if "s02-operator.sh before-migration" in c], out
    assert not [c for c in calls if "s03-operator" in c or "s04-operator" in c], calls


def test_relay_once_gets_the_address_of_the_stack(tmp_path: Path) -> None:
    code, out, calls = _make(tmp_path, "relay-once", role=0)
    assert code == 0 and calls[-1].endswith("env REVENUEOS_TEMPORAL_ADDRESS=127.0.0.1:1 venv/revenueos-relay --once"), out


def test_gate_stack_runs_the_operator_steps_in_order(tmp_path: Path) -> None:
    code, out, calls = _make(tmp_path, "migrate", "STACK=gate", role=3, rights=1)  # it asks neither question: its own steps come first
    steps = [s for c in calls for s in IN_ORDER if s in c]
    assert code == 0 and steps == IN_ORDER, out + "\n".join(calls)
    for step in ("s02-operator", "s03-operator", "s04-operator"):
        assert all(f"--dsns {step} " in c for c in calls if f"{step}.sh" in c), calls
    _, out, calls = _make(tmp_path / "suites", "test", "STACK=gate", role=3, rights=1)
    steps = [s for c in calls for s in IN_ORDER if s in c]
    assert steps == [s for s in IN_ORDER if "upgrade" not in s], out + "\n".join(calls)


@pytest.mark.parametrize("script", ["gate-a07.sh", "gate-s01.sh", "demo-s01.sh", "demo-s02.sh", "demo-s03.sh", "demo-s04.sh"])
def test_disposable_stacks_run_the_operator_steps_in_order(script: str) -> None:
    text = (REPO / "infra" / "local" / script).read_text(encoding="utf-8")
    code = " ".join(line for line in text.replace("\\\n", " ").splitlines() if not line.lstrip().startswith("#"))
    code = re.sub(r"(s0[234]-operator) (before|after)-", r"\1.sh \2-", code)
    places = [code.find(step) for step in IN_ORDER]
    assert -1 not in places and places == sorted(places), dict(zip(IN_ORDER, places, strict=True))
    if script not in ("demo-s02.sh", "demo-s03.sh", "demo-s04.sh"):  # these have a project of their own
        assert "--stack gate" in code and "--stack local" not in code


OWNERS_UPGRADE = "upgrade-local.sh"  # the one program that runs the operator steps on the local stack (S04 security review, section 22)
# Its calls: the two functions that pass a step on, and each call of them (SR-153 added ``lock-rights``).
OWNERS_STEPS = sorted(['"$2"', '"$3"', '"$stage" before-migration', "s04 lock-rights",
                       '"$stage" before-migration', "s04 lock-rights", '"$stage" after-migration'])


def _local_programs() -> dict[str, str]:
    """The operator scripts themselves are not looked at: they refuse there without the owner's word (test_s03_monitor_db.py, test_s04_agent_db.py)."""
    scripts = [f for f in (REPO / "infra" / "local").glob("*.sh") if f.name not in ("s03-operator.sh", "s04-operator.sh")]
    return {f.name: f.read_text(encoding="utf-8") for f in (REPO / "Makefile", *scripts, *(REPO / ".github").rglob("*.yml"))}


def _local_step_problems(programs: dict[str, str]) -> list[str]:
    """Who runs an operator step on the local stack, other than the owner's upgrade; and what that one does beyond its own steps."""
    found = []
    for name, text in programs.items():
        # The owner's word stands in no program, not even in a message: only the refusal of the step itself says it.
        found += [f"{name}: the word: {line.strip()}" for line in text.splitlines() if re.search("(MONITOR|AGENT|RIGHTS)_APPROVED", line)]
        code = [line.strip() for line in text.replace("\\\n", " ").splitlines() if not line.lstrip().startswith("#")]
        if name != OWNERS_UPGRADE:
            calls = [c for c in code if "--stack local" in c and re.search("(before|after)-migration|lock-rights|-operator", c)]
            # The message of `make` takes the name of the step from the list of missing roles.
            found += [f"{name}: {c}" for c in calls if not (name == "Makefile" and c.startswith("echo ") and "--dsns $$step infra/local/$$step.sh" in c)]
            found += [f"{name}: {c}" for c in code if OWNERS_UPGRADE in c and name != "Makefile"]
            continue
        found += [f"{name}: another stack: {c}" for c in code for stack in re.findall(r"(?:--stack[= ]|STACK=)(\S+)", c) if stack.strip("\"'") != "local"]
        found += [f"{name}: another project: {c}" for c in code for project in re.findall(r"COMPOSE_PROJECT_NAME=(\S+)", c) if project != "revenueos-local"]
        # A step is the last word of a call: of the script, or of the functions `operator` and `ask_operator` around it, which pass it on.
        steps = [m for c in code for m in re.findall(r"""-operator\.sh"?\s+("?[\w$-]+"?)""", c) if m != "gave"]
        steps += [m for c in code for m in re.findall(r"""\b(?:ask_operator|operator (?:dev|"\$db")) ((?:"\$stage"|s04) [^\s)"]+)""", c)]
        found += [f"{name}: not the calls that this check knows: {sorted(steps)}"] if sorted(steps) != OWNERS_STEPS else []
        calls = [c for c in code if re.search(r"\b(?:operator (?!dev |\"\$db\" )|ask_operator (?!\"\$stage\" |s04 ))", c) or ("-operator.sh" in c and not re.search(r"""-operator\.sh"?\s""", c))]
        found += [f"{name}: a call of another form: {c}" for c in calls]
    return found


def test_only_the_owners_upgrade_runs_a_step_on_the_local_stack() -> None:
    programs = _local_programs()
    assert _local_step_problems(programs) == []
    message = [line for line in programs["Makefile"].splitlines() if "--stack local" in line and "before-migration" in line]
    assert len(message) == 1 and OWNERS_UPGRADE in programs, message


@pytest.mark.parametrize("name, old, new", [
    pytest.param("demo-s04.sh", None, "infra/local/run-with-env.sh --stack local --db dev --dsns s04-operator infra/local/s04-operator.sh before-migration",
                 id="a-second-program"),
    pytest.param("rotate-local-passwords.sh", None, 'infra/local/run-with-env.sh --stack local --db "$1" --dsns "$2-operator" "infra/local/$2-operator.sh" "$3"',
                 id="a-second-program-with-the-same-function"),
    pytest.param("gate-s01.sh", None, "infra/local/upgrade-local.sh run", id="a-program-that-starts-the-upgrade"),
    pytest.param(OWNERS_UPGRADE, None, "REVENUEOS_S04_AGENT_APPROVED=yes", id="the-word"),
    pytest.param(OWNERS_UPGRADE, None, "# say REVENUEOS_S03_MONITOR_APPROVED", id="the-word-in-a-comment"),
    pytest.param(OWNERS_UPGRADE, None, "REVENUEOS_SR153_RIGHTS_APPROVED=yes", id="the-word-for-the-rights"),
    pytest.param("demo-s04.sh", None, "infra/local/run-with-env.sh --stack local --db dev --dsns s04-operator infra/local/s04-operator.sh lock-rights",
                 id="a-second-program-for-the-rights"),
    pytest.param(OWNERS_UPGRADE, "operator dev s04 lock-rights", "operator dev s04 before-migration", id="another-step-than-the-rights"),
    pytest.param(OWNERS_UPGRADE, "--stack local --db \"$1\" --dsns \"$2", "--stack gate --db \"$1\" --dsns \"$2", id="another-stack"),
    pytest.param(OWNERS_UPGRADE, "migrate STACK=local", "migrate STACK=gate", id="another-stack-of-make"),
    pytest.param(OWNERS_UPGRADE, "COMPOSE_PROJECT_NAME=revenueos-local", "COMPOSE_PROJECT_NAME=revenueos-gate", id="another-project"),
    pytest.param(OWNERS_UPGRADE, 'operator "$db" "$stage" after-migration', 'operator "$db" "$stage" drop-role', id="another-step"),
    pytest.param(OWNERS_UPGRADE, 'ask_operator "$stage" before-migration', 'ask_operator "$stage" --yes', id="another-step-in-the-question"),
    pytest.param(OWNERS_UPGRADE, '"infra/local/$1-operator.sh" "$2"', '"infra/local/$1-operator.sh" --yes "$2"', id="another-word-in-the-question"),
    pytest.param(OWNERS_UPGRADE, 'operator dev "$stage" before-migration', 'operator "$1" s04 before-migration', id="a-call-of-another-form"),
    pytest.param(OWNERS_UPGRADE, None, 'ask_operator "$1" lock-rights', id="a-question-of-another-form"),
])
def test_another_way_to_a_step_on_the_local_stack_is_found(name: str, old: str | None, new: str) -> None:
    programs = _local_programs()
    text = programs.get(name, "")
    if old is None:
        text += f"\n{new}\n"
    else:
        assert text.count(old) == 1, "vacuous"
        text = text.replace(old, new)
    assert _local_step_problems(programs | {name: text})
