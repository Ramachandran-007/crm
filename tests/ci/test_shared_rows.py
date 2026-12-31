"""Self-tests of ``check_shared_rows.py`` (SR-153; S04 design section 24.1): each rule must be able to fail.

Everything runs on small trees in temporary folders. The check of the repository itself is part of ``make scan-source``.
No container is started.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MODULE = "packages/persistence/src/revenueos_persistence/advisory_locks.py"
ELSEWHERE = "packages/usage/src/revenueos_usage/x.py"
TENANT = 'TENANT = SharedRow(5002, "tenants", text("SELECT status FROM tenants WHERE id = :t FOR SHARE"))\n'
GOOD = {MODULE: TENANT + 'A = text("SELECT pg_advisory_xact_lock_shared(:c, :k)")\n'}


def _check(root: Path, files: dict[str, str]) -> tuple[int, str]:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    command = [sys.executable, "-I", str(HERE / "check_shared_rows.py"), "--root", str(root)]
    r = subprocess.run(command, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


LOCKS = [
    "SELECT status FROM tenants WHERE id = :t FOR SHARE",
    "select 1\n  from public.tenants\n  for update",
    'SELECT 1 FROM ONLY "tenants" FOR NO KEY UPDATE SKIP LOCKED',
    "SELECT 1 FROM tenants FOR KEY SHARE NOWAIT",
    "SELECT 1 FROM goals g JOIN tenants t ON t.id = g.tenant_id FOR SHARE",
    "SELECT 1 FROM goals g, tenants AS t WHERE t.id = g.tenant_id FOR UPDATE OF g FOR SHARE OF t",
    "SELECT 1 FROM goals JOIN tenants ON true FOR SHARE OF goals, tenants",
    "WITH x AS (SELECT id FROM tenants FOR SHARE) SELECT 1 FROM x",
    "SELECT 1 FROM tenants /* the row */ FOR /* shared */ SHARE",
    "SELECT 1; SELECT 1 FROM tenants FOR SHARE",
    "LOCK TABLE tenants IN SHARE MODE",
    "LOCK public.tenants",
    "SELECT pg_advisory_xact_lock(5002, 1)",
    "SELECT PG_TRY_ADVISORY_LOCK(1)",
    "SELECT pg_advisory_unlock_all()",
]


@pytest.mark.parametrize("sql", LOCKS)
@pytest.mark.parametrize("path", [ELSEWHERE, "apps/api/src/revenueos_api/x.sql", "packages/persistence/migrations/versions/0009_x.py"])
def test_a_lock_in_another_place_is_one_finding(tmp_path: Path, path: str, sql: str) -> None:
    code, out = _check(tmp_path, GOOD | {path: sql if path.endswith(".sql") else f'A = 1\nB = text("""{sql}""")\n'})
    assert code == 1 and out.count("FINDING ") == 1 and f"FINDING {path}:" in out, out


@pytest.mark.parametrize(
    "line",
    [
        "from sqlalchemy import func\nA = func.pg_advisory_xact_lock(1, 2)",
        "A = select(x).with_for_update(read=True)",
        'A = f"SELECT 1 FROM {table} FOR SHARE"',
        'A = "SELECT 1 FROM {} FOR SHARE".format(table)',
        'A = "SELECT 1 FROM " + table + " FOR UPDATE"',
        'A = b"SELECT 1 FROM tenants FOR SHARE"',
        'A = "SELECT 1 FROM tenants " "FOR SHARE"',
    ],
)
def test_a_lock_written_in_another_way_fails(tmp_path: Path, line: str) -> None:
    code, out = _check(tmp_path, GOOD | {ELSEWHERE: line + "\n"})
    assert code == 1 and out.count("FINDING ") == 1 and f"FINDING {ELSEWHERE}:" in out, out


@pytest.mark.parametrize(
    "text",
    [
        "SELECT status FROM tenants WHERE id = :t",
        "SELECT 1 FROM goals WHERE id = :g FOR UPDATE",
        "SELECT 1 FROM goals g JOIN tenants t ON t.id = g.tenant_id FOR UPDATE OF g",
        "SELECT 1 FROM tenants; SELECT 1 FROM goals FOR UPDATE",
        "SELECT 1 FROM tenants -- FOR SHARE is taken by share_row",
        "CREATE POLICY p ON tenants FOR UPDATE TO revenueos_app USING (id IN (SELECT id FROM tenants))",
        "SELECT 1 FROM tenants_old FOR SHARE",
        "SELECT mode FROM pg_locks WHERE locktype = 'advisory'",
        "the tenants wait for shared work",
    ],
)
def test_what_locks_no_shared_row_passes(tmp_path: Path, text: str) -> None:
    code, out = _check(tmp_path, GOOD | {ELSEWHERE: f'"""Takes FOR SHARE on FROM tenants FOR SHARE."""\nA = """{text}"""\n'})
    assert code == 0 and "2 file(s) scanned, 0 finding(s)" in out, out


STEP = "infra/local/s04-operator.sh"
CATALOG = "packages/persistence/src/revenueos_persistence/role_catalog.py"
RIGHTS = "lock_rights() {\n  psql <<'SQL'\nREVOKE EXECUTE ON FUNCTION\n  pg_catalog.pg_advisory_lock(bigint), pg_catalog.pg_try_advisory_lock(integer, integer) FROM PUBLIC;\nVALUES ('pg_advisory_xact_lock(integer,integer)');\nSQL\n}\n"


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("infra/local/s07-operator.sh", "psql --stack gate -c 'SELECT status FROM tenants FOR UPDATE'\n"),
        ("infra/local/s07-operator.sh", "psql <<'SQL'\nSELECT pg_advisory_xact_lock(5003, 0);\nSQL\n"),
        ("infra/local/db/init/x.sh", "psql <<'SQL'\nLOCK TABLE tenants;\nSQL\n"),
        ("infra/local/x.py", 'A = "SELECT pg_advisory_lock(1)"\n'),
        # The exceptions are for these names, in this place, and for nothing else.
        ("infra/local/s03-operator.sh", "#!/bin/sh\n" + RIGHTS.replace(", pg_catalog.pg_try_advisory_lock(integer, integer)", "").replace("VALUES ('pg_advisory_xact_lock(integer,integer)');\n", "")),
        (STEP, "#!/bin/sh\n" + RIGHTS + "other() {\n  psql -c 'GRANT EXECUTE ON FUNCTION pg_advisory_lock(bigint) TO x'\n}\n"),
        (STEP, "#!/bin/sh\n" + RIGHTS.replace("SQL\n}", "SELECT pg_advisory_lock(1);\nSQL\n}")),
        (CATALOG, 'A = {"pg_advisory_lock(bigint)"}\nB = "SELECT pg_advisory_lock(1)"\n'),
        (CATALOG.replace("role_", ""), 'A = {"pg_advisory_lock(bigint)"}\n'),
    ],
)
def test_the_operators_scripts_and_the_edges_of_the_two_exceptions(tmp_path: Path, path: str, text: str) -> None:
    code, out = _check(tmp_path, GOOD | {path: text})
    assert code == 1 and out.count("FINDING ") == 1 and f"FINDING {path}:" in out, out


def test_the_step_the_catalog_and_reading_pg_locks_pass(tmp_path: Path) -> None:
    files = {
        STEP: "#!/bin/sh\n# SELECT pg_advisory_lock(1), and FROM tenants FOR SHARE\n" + RIGHTS,
        CATALOG: 'A = {"pg_advisory_lock(bigint)", "pg_advisory_unlock_all()"}\n',
        "packages/persistence/migrations/versions/0007_x.py": (
            'A = """CREATE FUNCTION f() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN\n'
            "  PERFORM 1 FROM pg_locks WHERE locktype = 'advisory' AND classid = 5002 AND pid = pg_backend_pid(); RETURN NEW; END $$" + '"""\n'
        ),
    }
    code, out = _check(tmp_path, GOOD | files)
    assert code == 0 and "4 file(s) scanned, 0 finding(s)" in out, out


def test_a_members_own_tests_may_lock_by_hand(tmp_path: Path) -> None:
    code, out = _check(tmp_path, GOOD | {"packages/usage/tests/test_x.py": f'A = "{LOCKS[0]}"\n'})
    assert code == 0 and "1 file(s) scanned" in out, out


@pytest.mark.parametrize(
    ("module", "message"),
    [
        ("", "holds no SharedRow that locks tenants"),
        ('A = text("SELECT status FROM tenants FOR SHARE")\n', "holds no SharedRow that locks tenants"),
        (TENANT.replace(" FOR SHARE", ""), "holds no SharedRow that locks tenants"),
        (TENANT + 'P = SharedRow(5002, "platform_control", text("SELECT 1 FROM platform_control FOR SHARE"))\n', ":2: class 5002 is used already, in line 1"),
        (TENANT.replace("5002", "NUMBER"), "write the class number as a number"),
    ],
    ids=["empty", "beside", "no-lock", "class-twice", "class-hidden"],
)
def test_the_module_itself_is_checked(tmp_path: Path, module: str, message: str) -> None:
    code, out = _check(tmp_path, {MODULE: module})
    assert code == 1 and out.count("FINDING ") == 1 and message in out, out


def test_a_moved_module_an_empty_tree_and_a_broken_file_do_not_pass(tmp_path: Path) -> None:
    assert _check(tmp_path / "a", {ELSEWHERE: "A = 1\n"}) == (1, f"FINDING {MODULE}: is missing\nshared-rows: 1 file(s) scanned, 1 finding(s)\n")
    assert _check(tmp_path / "b", {"README.md": ""})[0] == 2
    assert _check(tmp_path / "c", GOOD | {ELSEWHERE: "x = ("})[0] == 2


def test_the_check_runs_in_the_hosted_job() -> None:
    recipe = (REPO / "Makefile").read_text(encoding="utf-8").partition("\nscan-source:")[2].partition("\n\n")[0]
    assert "check_shared_rows.py\n" in recipe + "\n"
