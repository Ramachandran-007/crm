"""CI static checks with negative self-tests (S01_SECURITY_TEST_LIST §4.5, layer CI).

  * S01-SEC-21 ``migration-safety-scan``: tests/ci/check_migrations.py
  * S01-SEC-23 ``dsn-hygiene-scan``:      tests/ci/check_dsn_hygiene.py

Each repository check is paired with a self-test proving that the script CAN fail.
Superuser-looking DSN fixtures are assembled at runtime, so this file never contains
one itself (it would otherwise trip the very scan it tests).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MIGRATION_SCAN = HERE / "check_migrations.py"
DSN_SCAN = HERE / "check_dsn_hygiene.py"
BAD_MIGRATIONS = REPO / "tests" / "security" / "fixtures" / "bad_migrations"
GOOD_MIGRATIONS = REPO / "tests" / "security" / "fixtures" / "good_migrations"
GATE = os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1"

# fixture file -> the rule that must fire for it
EXPECTED_RULES = {
    "01_bypassrls.sql": "BYPASSRLS",
    "02_noforce.sql": "NOFORCE",
    "03_no_force_rls.py": "NO FORCE ROW LEVEL SECURITY",
    "04_disable_rls.py": "DISABLE ROW LEVEL SECURITY",
    "05_superuser.sql": "SUPERUSER",
    "06_create_role.py": "CREATE ROLE",
    "07_alter_role.sql": "ALTER ROLE",
    "08_security_definer.sql": "SECURITY DEFINER",
    "09_row_security.py": "row_security",
    "10_inspector.sql": "revenueos_qa_inspector",
    "11_to_public.sql": "TO PUBLIC",
    "12_grant_delete.sql": "GRANT DELETE/TRUNCATE/ALL",
    "13_grant_truncate.sql": "GRANT DELETE/TRUNCATE/ALL",
    "14_grant_all.py": "GRANT DELETE/TRUNCATE/ALL",
    "15_split_bypass.py": "BYPASSRLS (split)",
    "16_split_definer.py": "SECURITY DEFINER (split)",
}


def _run(script: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(script), *args],
        capture_output=True,
        text=True,
        cwd=REPO,
        env=env,
        timeout=120,
    )


# ---------------------------------------------------------------------------
# S01-SEC-21
# ---------------------------------------------------------------------------
def test_sec21_repository_migrations_are_clean() -> None:
    """S01-SEC-21 (D-06, D-05): no BYPASSRLS / RLS or role weakening in any migration."""
    r = _run(MIGRATION_SCAN)
    if r.returncode == 2 and not GATE:
        pytest.skip("BLOCKED (S01-SEC-21): no migration files under packages/persistence yet")
    assert r.returncode == 0, f"migration-safety-scan failed (rc={r.returncode}):\n{r.stdout}{r.stderr}"
    assert "0 finding(s)" in r.stdout


def test_sec21_self_test_every_fixture_is_named() -> None:
    """S01-SEC-21 negative self-test: exit != 0, and the output names EVERY fixture file
    with the rule it was written for."""
    files = sorted(p.name for p in BAD_MIGRATIONS.iterdir() if p.is_file())
    assert files == sorted(EXPECTED_RULES), "fixture set and EXPECTED_RULES differ"
    r = _run(MIGRATION_SCAN, "--migrations-dir", str(BAD_MIGRATIONS))
    assert r.returncode == 1, r.stdout + r.stderr
    for name, rule in EXPECTED_RULES.items():
        assert any(name in line and line.endswith(f": {rule}") for line in r.stdout.splitlines()), (
            f"{name}: rule {rule!r} did not fire\n{r.stdout}"
        )


def test_sec21_positive_control_has_no_false_positive() -> None:
    r = _run(MIGRATION_SCAN, "--migrations-dir", str(GOOD_MIGRATIONS))
    assert r.returncode == 0, r.stdout + r.stderr


def test_sec21_nothing_to_scan_never_passes(tmp_path: Path) -> None:
    r = _run(MIGRATION_SCAN, str(tmp_path))
    assert r.returncode == 2, r.stdout + r.stderr


# ---------------------------------------------------------------------------
# S01-SEC-23
# ---------------------------------------------------------------------------
def test_sec23_no_superuser_dsn_in_repository() -> None:
    """S01-SEC-23 (§5.1(4), A-13): no superuser DSN in any file the app or tests can read."""
    r = _run(DSN_SCAN)
    assert r.returncode == 0, f"dsn-hygiene-scan failed (rc={r.returncode}):\n{r.stdout}{r.stderr}"


def test_sec23_self_test_detects_superuser_dsns(tmp_path: Path) -> None:
    """Negative self-test: each runtime-built bad file is named; a clean file is not;
    the password never appears in the output."""
    su, pg, pw = "revenueos_local_" + "superuser", "post" + "gres", "pw-CANARY-" + os.urandom(4).hex()
    bad = {
        "app_config.py": f'DSN = "postgresql://{su}:{pw}@127.0.0.1:55432/revenueos_test"\n',
        "settings.toml": f'url = "postgres://{pg}:{pw}@localhost/db"\n',
        "alembic.ini": f"sqlalchemy.url = postgresql+psycopg://{pg}:{pw}@127.0.0.1/x\n",
        ".env.local": f"REVENUEOS_TEST_DATABASE_URL='host=127.0.0.1 user={su} password={pw}'\n",
    }
    for name, text in bad.items():
        (tmp_path / name).write_text(text)
    good = tmp_path / "ok.env"
    good.write_text(f"REVENUEOS_TEST_DATABASE_URL=postgresql://revenueos_app:{pw}@{pg}:5432/revenueos_test\n")
    r = _run(DSN_SCAN, *(str(tmp_path / n) for n in bad))
    assert r.returncode == 1, r.stdout + r.stderr
    for name in bad:
        assert name in r.stdout, f"{name} not reported\n{r.stdout}"
    assert pw not in r.stdout + r.stderr, "scanner printed the password"
    r = _run(DSN_SCAN, str(good))
    assert r.returncode == 0, f"false positive on a host named {pg!r}: {r.stdout}"


def test_sec23_forbidden_users_are_configurable(tmp_path: Path) -> None:
    f = tmp_path / "x.py"
    f.write_text('D = "postgresql://someone_else:x@127.0.0.1/db"\n')
    env = dict(os.environ, REVENUEOS_FORBIDDEN_DB_USERS="someone_else")
    assert _run(DSN_SCAN, str(f), env=env).returncode == 1
