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
        ".env.local": f"REVENUEOS_APP_DATABASE_URL='host=127.0.0.1 user={su} password={pw}'\n",
    }
    for name, text in bad.items():
        (tmp_path / name).write_text(text)
    good = tmp_path / "ok.env"
    good.write_text(f"REVENUEOS_APP_DATABASE_URL=postgresql://revenueos_app:{pw}@{pg}:5432/revenueos_test\n")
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


def test_sec23_docs_are_scanned_and_example_placeholders_allowed(tmp_path: Path) -> None:
    """S01-ratified §8 "Secret scan scope": no docs/** exclusion; the only allowance is an
    explicit ``example-*`` placeholder password. Self-test on a throwaway git repository."""
    su = "revenueos_local_" + "superuser"
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "docs").mkdir()
    real_looking = "Tr0ub4dor" + "-" + "local7"  # assembled at runtime; never a literal in the repo
    for user in (su, "post" + "gres"):
        (tmp_path / "docs" / "spec.md").write_text(f"run with postgresql://{user}:{real_looking}@127.0.0.1:1/none\n")
        r = _run(DSN_SCAN, "--root", str(tmp_path))
        assert r.returncode == 1 and "docs/spec.md" in r.stdout, f"docs/** must be scanned\n{r.stdout}{r.stderr}"
        assert real_looking not in r.stdout + r.stderr, "scanner printed the password"
    (tmp_path / "docs" / "spec.md").write_text(f"run with postgresql://{su}:example-password@127.0.0.1:1/none\n")
    r = _run(DSN_SCAN, "--root", str(tmp_path))
    assert r.returncode == 0, f"example-* placeholder should be allowlisted\n{r.stdout}"
    # The form Platform uses in docs/security/S01_SECURITY_TEST_LIST.md.
    (tmp_path / "docs" / "spec.md").write_text("postgresql://example-superuser:example-password@127.0.0.1:1/none\n")
    r = _run(DSN_SCAN, "--root", str(tmp_path))
    assert r.returncode == 0, f"the docs example-* placeholder DSN should be allowed\n{r.stdout}"
    # The allowance is the PASSWORD placeholder only: a superuser DSN without one is still a finding.
    (tmp_path / "docs" / "spec.md").write_text(f"postgresql://{su}@127.0.0.1/none and postgresql://{su}:example-x@h/d\n")
    r = _run(DSN_SCAN, "--root", str(tmp_path))
    assert r.returncode == 1, f"password-less superuser DSN must still be found\n{r.stdout}"


RETIRED_DSN_NAMES = ("REVENUEOS_TEST_DATABASE_URL", "REVENUEOS_TEST_MIGRATION_DATABASE_URL")
RETIRED_ALLOWED_FILES = {
    # the one place that lists the retired names in order to refuse them
    "tests/revenueos_testlib.py",
    # the docstring of the gate that refuses them
    "tests/conftest.py",
    # the self-tests of that refusal
    "tests/security/test_superuser_guard.py",
    # this check
    "tests/ci/test_ci_checks.py",
}


def test_retired_dsn_names_not_used_in_tests() -> None:
    """S01-ratified §8.2: DSN variables are role-named only; the retired names have no alias in
    tests/**. They may appear only where the suite refuses them."""
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "tests"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    offenders = []
    for rel in sorted({p for p in out.split("\0") if p}):
        path = REPO / rel
        if rel in RETIRED_ALLOWED_FILES or "/artifacts/" in rel or not path.is_file():
            continue
        text = path.read_text(errors="replace")
        offenders += [f"{rel}: {name}" for name in RETIRED_DSN_NAMES if name in text]
    assert not offenders, "retired DSN names referenced: " + "; ".join(offenders)


# ---------------------------------------------------------------------------
# S01-SEC-59 (A-03, D-16): no channel / outbound adapter in S01
# ---------------------------------------------------------------------------
OUTBOUND_SCAN = HERE / "check_no_outbound.py"


@pytest.mark.S01_SEC_59
def test_sec59_no_outbound_adapters_in_api() -> None:
    """S01-SEC-59: the API package's non-test source imports no outbound client and its lock /
    requirements list none. Absent API source -> skipped (FAIL in gate mode): a scan of nothing
    proves nothing."""
    if not (REPO / "apps" / "api" / "src").is_dir():
        msg = "apps/api/src absent: no API source to scan yet"
        if GATE:
            pytest.fail("gate mode: " + msg, pytrace=False)
        pytest.skip(msg)
    r = _run(OUTBOUND_SCAN)
    assert r.returncode == 0, f"no-outbound-adapters failed (rc={r.returncode}):\n{r.stdout}{r.stderr}"


@pytest.mark.S01_SEC_59
def test_sec59_self_test(tmp_path: Path) -> None:
    """Negative self-test: each runtime-built offender is reported; test files and a clean module are not."""
    src = tmp_path / "apps" / "api" / "src" / "pkg"
    src.mkdir(parents=True)
    offenders = {
        "mail.py": "import smtplib\n",
        "sms.py": "from twilio.rest import Client\n",
        "multi.py": "import os, requests\n",
        "dyn.py": "import importlib\nm = importlib.import_module('aiohttp')\n",
        "client.py": "import httpx\n",
        "aws.py": "from boto3 import client\n",
    }
    for name, text in offenders.items():
        (src / name).write_text(text)
    (src / "clean.py").write_text("import json\nfrom pydantic import BaseModel\n# requests are validated here\n")
    tests_dir = tmp_path / "apps" / "api" / "src" / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_x.py").write_text("import httpx\n")
    (tmp_path / "apps" / "api" / "uv.lock").write_text('[[package]]\nname = "sendgrid"\nversion = "1"\n\n[[package]]\nname = "httpx"\n')
    r = _run(OUTBOUND_SCAN, "--root", str(tmp_path))
    assert r.returncode == 1, r.stdout + r.stderr
    for name in offenders:
        assert name in r.stdout, f"{name} not reported\n{r.stdout}"
    assert "uv.lock" in r.stdout and "'sendgrid'" in r.stdout
    assert "clean.py" not in r.stdout and "test_x.py" not in r.stdout and "'httpx'" not in r.stdout.split("uv.lock")[-1]
    (src.parent.parent / "clean_only").mkdir()
    r = _run(OUTBOUND_SCAN, str(src / "clean.py"))
    assert r.returncode == 0, r.stdout
    r = _run(OUTBOUND_SCAN, "--root", str(tmp_path / "nothing-here"))
    assert r.returncode == 2, "scanning nothing must not pass"


def test_sr07_imperative_xfail_is_a_failure(tmp_path: Path) -> None:
    """SR-07 self-test: the suite's conftest turns an imperative ``pytest.xfail()`` into a FAILURE
    (and still rejects an ``xfail`` marker at collection). Runs a throwaway test file in a child
    pytest that loads tests/conftest.py as a plugin, with a clean, non-gate environment."""
    (tmp_path / "test_imperative.py").write_text(
        "import pytest\n\ndef test_x():\n    pytest.xfail('would hide a failure')\n"
    )
    (tmp_path / "marked").mkdir()
    (tmp_path / "marked" / "test_marked.py").write_text(
        "import pytest\n\n@pytest.mark.xfail(strict=True)\ndef test_y():\n    assert False\n"
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.endswith("DATABASE_URL") and not k.startswith("PYTEST_") and k != "REVENUEOS_REQUIRE_IMPLEMENTATION"
    }
    env["PYTHONPATH"] = str(REPO / "tests")

    def child(target: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "conftest"]
            + ["--rootdir", str(tmp_path), str(target)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    r = child(tmp_path / "test_imperative.py")
    out = r.stdout + r.stderr
    assert r.returncode == 1 and "1 failed" in out and "xfail" in out and "xfailed" not in out, out[-2000:]
    r = child(tmp_path / "marked" / "test_marked.py")
    out = r.stdout + r.stderr
    assert r.returncode == 4 and "xfail is forbidden" in out, out[-2000:]
