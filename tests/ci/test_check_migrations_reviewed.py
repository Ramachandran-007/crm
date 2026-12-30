"""Pass 3 of ``migration-safety-scan``: reviewed policies, grants and receipt constraints
(SR-80, SR-86; S02-SEC-56). Every case is text that is never applied to a database."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCAN = HERE / "check_migrations.py"
VERSIONS = REPO / "packages/persistence/src/revenueos_persistence/migrations/versions"
M0001 = VERSIONS / "0001_a07_tenant_tables_rls.py"
M0003 = VERSIONS / "0003_s02_events.py"
D05 = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

# The reviewer's probe (S02_SECURITY_REVIEW section 4.2) and the two constraints of SR-86.
PROBE = [
    ("CREATE POLICY widen_goals ON goals USING (true)", "POLICY NOT REVIEWED: create policy widen_goals"),
    (
        "CREATE POLICY audit_read ON audit_log FOR SELECT TO revenueos_relay USING (true)",
        "POLICY NOT REVIEWED: create policy audit_read",
    ),
    ("GRANT UPDATE ON goals TO revenueos_app", "GRANT NOT REVIEWED: grant update on goals"),
    ("GRANT SELECT ON audit_log TO revenueos_relay", "GRANT NOT REVIEWED: grant select on audit_log"),
    (
        "ALTER POLICY goals_tenant_isolation ON goals USING (true)",
        "POLICY NOT REVIEWED: alter policy goals_tenant_isolation",
    ),
    (
        "DROP POLICY goal_requests_purge_limit ON goal_requests",
        "POLICY NOT REVIEWED: drop policy goal_requests_purge_limit",
    ),
    (
        "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk",
        "RECEIPT CONSTRAINT TOUCHED: outbox_events_receipt_fk",
    ),
    (
        "ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_published_needs_receipt",
        "RECEIPT CONSTRAINT TOUCHED: outbox_events_published_needs_receipt",
    ),
]


def scan(tmp_path: Path, files: dict[str, str]) -> tuple[int, list[str]]:
    d = tmp_path / "migrations"
    d.mkdir(exist_ok=True)
    for name, text in files.items():
        (d / name).write_text(text)
    r = subprocess.run(
        [sys.executable, "-I", str(SCAN), "--migrations-dir", str(d)], capture_output=True, text=True, timeout=60
    )
    return r.returncode, [line.split(": ", 1)[1] for line in r.stdout.splitlines() if line.startswith("FINDING ")]


def scan_repository_copy(
    tmp_path: Path, text_0003: str | None = None, change: Callable[[Path], object] = lambda _versions: None
) -> tuple[int, list[str]]:
    """The scan's own code in a copy of the repository layout, where 0003 stands at its trusted path. ``change`` may do
    anything to the versions folder of the copy."""
    root = tmp_path / "repo"
    versions = root / VERSIONS.relative_to(REPO)
    shutil.copytree(VERSIONS, versions, ignore=shutil.ignore_patterns("__pycache__"))
    if text_0003 is not None:
        (versions / M0003.name).write_text(text_0003)
    change(versions)
    (root / "tests/ci").mkdir(parents=True)
    script = shutil.copy(SCAN, root / "tests/ci" / SCAN.name)
    r = subprocess.run([sys.executable, "-I", str(script)], capture_output=True, text=True, timeout=60)
    return r.returncode, [line.split(": ", 1)[1] for line in r.stdout.splitlines() if line.startswith("FINDING ")]


CHANGED_0003 = "0003 IS NOT THE REVIEWED FILE (sha256)"


def migration(*statements: str, function: str = "upgrade") -> str:
    return f"def {function}():\n" + "".join(f'    op.execute("""{s}""")\n' for s in statements)


@pytest.mark.parametrize("suffix", [".py", ".sql"])
def test_reviewer_probe_gives_exactly_eight_findings(tmp_path: Path, suffix: str) -> None:
    statements = [s for s, _ in PROBE]
    text = migration(*statements) if suffix == ".py" else ";\n".join(statements) + ";\n"
    rc, found = scan(tmp_path, {f"0004_probe{suffix}": text})
    assert rc == 1
    assert len(found) == 8, found
    for _, expected in PROBE:
        assert sum(f.startswith(expected) for f in found) == 1, (expected, found)


def test_the_repository_migrations_are_clean(tmp_path: Path) -> None:
    r = subprocess.run([sys.executable, "-I", str(SCAN)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout
    assert scan_repository_copy(tmp_path, M0003.read_text()) == (0, [])


def test_0003_is_trusted_by_its_path_not_by_its_name(tmp_path: Path) -> None:
    """SR-96: the reviewed bytes under the same name in another directory get no permission."""
    rc, found = scan(tmp_path, {M0003.name: M0003.read_text()})
    assert rc == 1
    for name in ("outbox_events_relay", "goal_requests_purge", "m0003_backfill"):
        assert any(f.startswith(f"POLICY NOT REVIEWED: create policy {name} ") for f in found), name
    assert "RECEIPT CONSTRAINT TOUCHED: outbox_events_receipt_fk" in found


def test_any_change_of_0003_is_refused(tmp_path: Path) -> None:
    """SR-96: also one that the lists accept, here a comment at the end."""
    assert scan_repository_copy(tmp_path, M0003.read_text() + "# x\n") == (1, [CHANGED_0003])


REVIEWED = (
    "0001_a07_tenant_tables_rls.py", "0002_goal_status_paused_budget.py", "0003_s02_events.py", "0004_s03_operations.py",
    "0005_s04_planner.py",
)  # fmt: skip


def test_no_migration_is_missing_in_the_list_above() -> None:
    assert REVIEWED == tuple(sorted(f.name for f in VERSIONS.glob("0*.py")))


@pytest.mark.S03_SEC_03
@pytest.mark.parametrize("name", REVIEWED)
def test_one_changed_byte_of_a_reviewed_migration_is_found(tmp_path: Path, name: str) -> None:
    def change(versions: Path) -> None:
        raw = bytearray((versions / name).read_bytes())
        raw[raw.index(b".")] = ord("!")  # the first full stop, in the docstring: the file still does the same
        (versions / name).write_bytes(raw)

    rc, found = scan_repository_copy(tmp_path, change=change)
    assert rc == 1 and f"{name[:4]} IS NOT THE REVIEWED FILE (sha256)" in found, found


@pytest.mark.S03_SEC_03
@pytest.mark.parametrize("name", REVIEWED)
def test_a_missing_reviewed_migration_is_found(tmp_path: Path, name: str) -> None:
    rc, found = scan_repository_copy(tmp_path, change=lambda versions: (versions / name).unlink())
    assert (rc, found) == (1, ["A REVIEWED MIGRATION IS MISSING"])


HARMLESS = "def upgrade():\n    pass\n"
UNREVIEWED: dict[str, Callable[[Path], object]] = {
    "0005_new.py": lambda v: (v / "0005_new.py").write_text(HARMLESS),
    "0002_copy.py": lambda v: shutil.copy(v / REVIEWED[1], v / "0002_copy.py"),
    "notes.txt": lambda v: (v / "notes.txt").write_text("nothing\n"),
    "0005_new.pyc": lambda v: (v / "0005_new.pyc").write_bytes(b"\0"),
    "folder": lambda v: (v / "folder").mkdir(),
    "0005_link.py": lambda v: (v / "0005_link.py").symlink_to("nowhere.py"),
}


@pytest.mark.S03_SEC_03
@pytest.mark.parametrize("name", UNREVIEWED)
def test_anything_else_in_the_versions_folder_is_found(tmp_path: Path, name: str) -> None:
    rc, found = scan_repository_copy(tmp_path, change=UNREVIEWED[name])
    assert (rc, found) == (1, ["NOT A REVIEWED MIGRATION (after its review, add its sha256 to REVIEWED_FILES)"])


@pytest.mark.S03_SEC_03
def test_python_s_own_cache_folder_is_no_finding(tmp_path: Path) -> None:
    assert scan_repository_copy(tmp_path, change=lambda v: (v / "__pycache__").mkdir()) == (0, [])


def test_compliant_new_table_is_accepted(tmp_path: Path) -> None:
    text = f'''EXPR = "{D05}"
def upgrade():
    op.execute(f"CREATE POLICY notes_tenant_isolation ON notes USING (tenant_id = {{EXPR}}) "
               f"WITH CHECK (tenant_id = {{EXPR}})")
    op.execute("GRANT SELECT, INSERT ON goals TO revenueos_app")
    op.execute("GRANT UPDATE (status, row_version) ON goals TO revenueos_app")
'''
    assert scan(tmp_path, {"0004_ok.py": text}) == (0, [])


BAD = {
    "isolation without WITH CHECK": f"CREATE POLICY goals_tenant_isolation ON goals USING (tenant_id = {D05})",
    "isolation or true": (
        f"CREATE POLICY goals_tenant_isolation ON goals USING (tenant_id = {D05} OR true) WITH CHECK (tenant_id = {D05})"
    ),
    "isolation name on another table": (
        f"CREATE POLICY goals_tenant_isolation ON audit_log USING (tenant_id = {D05}) WITH CHECK (tenant_id = {D05})"
    ),
    "backfill policy outside 0003": (
        "CREATE POLICY m0003_backfill ON outbox_events FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
    ),
    "role policy outside 0003": (
        "CREATE POLICY goal_requests_purge ON goal_requests FOR DELETE TO revenueos_purge USING (expires_at <= now())"
    ),
    "table-wide relay read": "GRANT SELECT ON outbox_events TO revenueos_relay",
    "relay reads the payload": "GRANT SELECT (id, payload) ON outbox_events TO revenueos_relay",
    "app rewrites the budget": "GRANT UPDATE (max_model_spend_minor) ON goals TO revenueos_app",
    "app reads the audit log": "GRANT SELECT, INSERT ON audit_log TO revenueos_app",
    "table-wide outbox insert": "GRANT INSERT ON outbox_events TO revenueos_app",
    "unknown role": "GRANT SELECT ON goals TO someone_else",
    "every table": "GRANT SELECT ON ALL TABLES IN SCHEMA public TO revenueos_app",
    "grant option": "GRANT SELECT ON goals TO revenueos_app WITH GRANT OPTION",
    "role membership": "GRANT revenueos_owner TO revenueos_app",
    "default privileges": "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO revenueos_relay",
    "cascade": "ALTER TABLE consumer_inbox DROP CONSTRAINT consumer_inbox_pkey CASCADE",
    "disabled trigger": "ALTER TABLE outbox_events DISABLE TRIGGER USER",
    "receipt column": "ALTER TABLE outbox_events DROP COLUMN delivered_by",
}


@pytest.mark.parametrize("case", BAD)
def test_each_widening_statement_is_found(tmp_path: Path, case: str) -> None:
    rc, found = scan(tmp_path, {"0004_bad.py": migration(BAD[case])})
    assert rc == 1 and found, case


# S03-SEC-55: what 0004 must not be able to widen. Text only, as above.
WIDER_0004 = {
    "monitor reads the audit log": (
        "CREATE POLICY audit_log_monitor ON audit_log FOR SELECT TO revenueos_monitor USING (true)", "POLICY NOT REVIEWED"),
    "app updates operations": ("GRANT UPDATE ON goal_operations TO revenueos_app", "GRANT NOT REVIEWED"),
    "monitor reads one column more": ("GRANT SELECT (original_intent) ON goals TO revenueos_monitor", "GRANT NOT REVIEWED"),
    "monitor policy to public": (
        "CREATE POLICY goals_monitor ON goals FOR SELECT TO PUBLIC USING (true)", "POLICY NOT REVIEWED"),
}


@pytest.mark.S03_SEC_55
@pytest.mark.parametrize("case", WIDER_0004)
def test_each_widening_of_0004_is_found(tmp_path: Path, case: str) -> None:
    statement, finding = WIDER_0004[case]
    rc, found = scan(tmp_path, {"0005_probe.py": migration(statement)})
    assert rc == 1 and any(f.startswith(finding) for f in found), found


@pytest.mark.parametrize(
    "text",
    [
        'def upgrade():\n    op.execute("CREATE POL" + "ICY x ON goals USING (true)")\n',
        'def upgrade():\n    op.execute("CREATE POLICY x "\n               "ON goals USING (true)")\n',
        'def upgrade():\n    for t in ("goals",):\n        op.execute(f"CREATE POLICY {t}_tenant_isolation ON {t} USING (true)")\n',
        "# CREATE POLICY x ON goals USING (true)\n",
        "def upgrade(:\n",
    ],
    ids=["split token", "joined literals", "built name", "comment", "not python"],
)
def test_text_that_cannot_be_matched_is_a_finding(tmp_path: Path, text: str) -> None:
    rc, found = scan(tmp_path, {"0004_bad.py": text})
    assert rc == 1 and found


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("USING (quarantined_at IS NULL) WITH CHECK (true)", "USING (true) WITH CHECK (true)"),
        ("interval '300 seconds'", "interval '300 days'"),
        ('    x("DROP POLICY m0003_backfill ON domain_events")\n', ""),
        ("AS RESTRICTIVE FOR DELETE", "FOR DELETE"),
        ("GRANT INSERT ON audit_log", "GRANT SELECT, INSERT ON audit_log"),
    ],
)
def test_a_changed_0003_is_found(tmp_path: Path, old: str, new: str) -> None:
    text = M0003.read_text()
    assert old in text
    rc, found = scan_repository_copy(tmp_path, text.replace(old, new))
    assert rc == 1 and CHANGED_0003 in found
    assert len(found) > 1  # the lists refuse it too, not only the pin


def test_0003_may_drop_the_receipt_only_in_its_downgrade(tmp_path: Path) -> None:
    text = M0003.read_text()
    drop = '    x("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk")\n'
    assert text.count(drop) == 1
    moved = text.replace(drop, "").replace("\n\ndef downgrade()", "\n" + drop + "\n\ndef downgrade()")
    rc, found = scan_repository_copy(tmp_path, moved)
    assert rc == 1 and "RECEIPT CONSTRAINT TOUCHED: outbox_events_receipt_fk" in found


def test_the_loop_of_0001_is_accepted_only_for_its_frozen_bytes(tmp_path: Path) -> None:
    assert scan(tmp_path, {M0001.name: M0001.read_text()}) == (0, [])
    rc, found = scan(tmp_path, {M0001.name: M0001.read_text() + "\n"})
    assert rc == 1 and any(f.startswith("POLICY NOT REVIEWED") for f in found)
