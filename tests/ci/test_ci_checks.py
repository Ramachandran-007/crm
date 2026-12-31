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

from revenueos_testlib import report_blocked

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
    if r.returncode == 2:
        report_blocked("S01-SEC-21: no migration files under packages/persistence yet")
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
    """The committed fixture, unchanged (SR-97)."""
    assert list(GOOD_MIGRATIONS.glob("*.py"))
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
    # S01-SEC-86(c): the API-side self-test (the API must not treat the retired name as an alias)
    "tests/security/test_profile_safety.py",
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


# ---------------------------------------------------------------------------
# S01-SEC-87 (SR-06): a test that reports BLOCKED FAILS in gate mode (never skipped, never PASS)
# ---------------------------------------------------------------------------
SR06_CASES = {
    "a_marker": (
        "import pytest\n\n"
        "@pytest.fixture\n"
        "def side_effect(tmp_path_factory):\n"
        "    (tmp_path_factory.getbasetemp().parent / 'FIXTURE_WAS_SET_UP').write_text('x')\n\n"
        "@pytest.mark.blocked('x')\n"
        "def test_a(side_effect):\n"
        "    pass\n"
    ),
    "b_skip_call": "import pytest\n\ndef test_b():\n    pytest.skip('BLOCKED: x')\n",
    "c_print_and_return": "def test_c():\n    assert 1 + 1 == 2\n    print('S01-SEC-xx partial check BLOCKED: VAR unset')\n",
    "d_requires_env": (
        "import pytest\n\n@pytest.mark.requires_env('QA_SR06_SURELY_UNSET_VARIABLE')\ndef test_d():\n    pass\n"
    ),
    "f_fixture_skip": (
        "import pytest\n\n@pytest.fixture\ndef fx():\n    pytest.skip('BLOCKED: fixture-level')\n\n"
        "def test_f(fx):\n    pass\n"
    ),
    # SR-15: BLOCKED is a structured signal; catching the helper's exception does not make the test pass.
    "g_caught_blocked": (
        "from revenueos_testlib import report_blocked\n\n"
        "def test_g():\n    try:\n        report_blocked('caught on purpose')\n    except BaseException:\n        pass\n"
    ),
}

# SR-15 (a): skips raised while COLLECTING a module (the reviewer's reproduction: module-level BLOCKED skip
# plus one passing test gave ``1 passed, 1 skipped``, exit 0). Each case: one module that skips at import,
# one module with a passing test.
SR15_COLLECT_CASES = {
    "module_skip": "import pytest\n\npytest.skip('BLOCKED: module-level', allow_module_level=True)\n\ndef test_m():\n    pass\n",
    "importorskip": "import pytest\n\npytest.importorskip('qa_sr15_surely_missing_module')\n\ndef test_i():\n    pass\n",
    "module_report_blocked": (
        "from revenueos_testlib import report_blocked\n\nreport_blocked('module-level helper')\n\ndef test_r():\n    pass\n"
    ),
}
SR15_PASSING = "def test_ok():\n    assert True\n"


def _sr06_child(
    tmp_path: Path, name: str, gate: bool, *, files: dict[str, str] | None = None, extra: tuple[str, ...] = ()
) -> tuple[subprocess.CompletedProcess, str]:
    d = tmp_path / ("gate" if gate else "dev") / name
    d.mkdir(parents=True)
    for fname, text in (files or {f"test_{name}.py": SR06_CASES[name]}).items():
        (d / fname).write_text(text)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.endswith("DATABASE_URL")
        and not k.startswith("PYTEST_")
        and not k.startswith("REVENUEOS_")
        and k != "QA_SR06_SURELY_UNSET_VARIABLE"
    }
    env["PYTHONPATH"] = str(REPO / "tests")
    if gate:
        # Gate mode demands the REQUIRED_ENV set; dummy values that are never contacted.
        # DSNs assembled at run time; ``example-*`` placeholders only, port 1, no server.
        dsn = "postgresql" + "://example-user:example-pw@127.0.0.1:1/example_db"
        env.update(
            REVENUEOS_REQUIRE_IMPLEMENTATION="1",
            REVENUEOS_API_URL="http://127.0.0.1:1",
            REVENUEOS_INSPECTOR_DATABASE_URL=dsn,
            REVENUEOS_APP_DATABASE_URL=dsn,
            REVENUEOS_TOKEN_TENANT_A="example-token-a",
            REVENUEOS_TOKEN_TENANT_B="example-token-b",
        )
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "-p", "conftest",
         "--basetemp", str(d / "bt"), "--rootdir", str(d), *extra, str(d)],
        cwd=d,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return r, r.stdout + r.stderr


def _summary(out: str) -> str:
    """The final pytest summary line, e.g. ``1 failed in 0.01s`` (with or without ``=`` padding)."""
    import re

    rx = re.compile(r"^=*\s*(\d+ [a-z]+(, \d+ [a-z]+)*) in [\d.]+s\b")
    lines = [m.group(1) for ln in out.splitlines() if (m := rx.match(ln.strip()))]
    return lines[-1] if lines else out[-500:]


@pytest.mark.S01_SEC_87
@pytest.mark.parametrize("name", sorted(SR06_CASES))
def test_sr06_blocked_fails_in_gate_mode(tmp_path: Path, name: str) -> None:
    """S01-SEC-87 (a)-(d) (+ (f) a fixture that skips): gate mode -> exit 1 and the summary shows
    ``1 failed`` with no skipped/passed/error; the failure text names BLOCKED or the unset variable.
    (a) additionally proves no fixture of a blocked test is set up in gate mode."""
    r, out = _sr06_child(tmp_path, name, gate=True)
    summary = _summary(out)
    assert r.returncode == 1, out[-2000:]
    assert "1 failed" in summary and "skipped" not in summary and "passed" not in summary and "error" not in summary, summary
    assert "BLOCKED" in out or "QA_SR06_SURELY_UNSET_VARIABLE" in out, out[-2000:]
    if name == "a_marker":
        assert not (tmp_path / "gate" / name / "FIXTURE_WAS_SET_UP").exists(), "a blocked test's fixture was set up"


@pytest.mark.S01_SEC_87
@pytest.mark.parametrize("name", sorted(SR06_CASES))
def test_sr06_blocked_skips_in_dev_mode(tmp_path: Path, name: str) -> None:
    """S01-SEC-87 dev mode: (a)-(d), (f) SKIP with a reason starting ``BLOCKED`` or ``S01 implementation
    not available``; never PASS."""
    r, out = _sr06_child(tmp_path, name, gate=False)
    summary = _summary(out)
    assert r.returncode == 0, out[-2000:]
    assert "1 skipped" in summary and "passed" not in summary and "failed" not in summary, summary
    skip_lines = [ln for ln in out.splitlines() if ln.startswith("SKIPPED")]
    assert skip_lines and all(
        ("BLOCKED" in ln) or ("S01 implementation not available" in ln) for ln in skip_lines
    ), skip_lines


@pytest.mark.S01_SEC_87
@pytest.mark.parametrize("name", sorted(SR15_COLLECT_CASES))
def test_sr15_collection_skip_fails_in_gate_mode(tmp_path: Path, name: str) -> None:
    """SR-15 (a), the reviewer's reproduction: gate mode, a module that skips while being COLLECTED plus a
    module with one passing test. Before the fix: ``1 passed, 1 skipped``, exit 0. Now: non-zero exit, the
    collect report is an error naming SR-15, and nothing is reported skipped."""
    files = {f"test_{name}.py": SR15_COLLECT_CASES[name], "test_passing.py": SR15_PASSING}
    r, out = _sr06_child(tmp_path, name, gate=True, files=files)
    summary = _summary(out)
    assert r.returncode not in (0, 5), out[-2000:]
    assert "error" in summary and "skipped" not in summary, summary
    # the helper already FAILS at module level in gate mode; the two raw skips are converted by SR-15
    expected = "BLOCKED: module-level helper" if name == "module_report_blocked" else "gate mode (SR-15)"
    assert expected in out, out[-2000:]


@pytest.mark.S01_SEC_87
@pytest.mark.parametrize("name", sorted(SR15_COLLECT_CASES))
def test_sr15_collection_skip_dev_mode_is_reported_skipped(tmp_path: Path, name: str) -> None:
    """SR-15 (a) dev-mode control: the same layout is ``1 passed, 1 skipped``, exit 0 (dev mode may skip),
    proving the gate-mode failure above comes from the gate policy, not from a broken fixture."""
    files = {f"test_{name}.py": SR15_COLLECT_CASES[name], "test_passing.py": SR15_PASSING}
    r, out = _sr06_child(tmp_path, name, gate=False, files=files)
    assert r.returncode == 0, out[-2000:]
    assert _summary(out) == "1 passed, 1 skipped", _summary(out)


@pytest.mark.S01_SEC_87
@pytest.mark.parametrize("flag", ["-s", "--capture=no"])
def test_sr15_print_blocked_under_s_never_passes_gate(tmp_path: Path, flag: str) -> None:
    """SR-15 (b), the reviewer's reproduction: a test that only prints BLOCKED passed under ``-s``. Gate mode
    now refuses uncaptured runs outright (usage error, exit 4), so nothing printed can escape the report."""
    r, out = _sr06_child(tmp_path, "c_print_and_return", gate=True, extra=(flag,))
    assert r.returncode == 4, out[-2000:]
    assert "SR-15" in out and "passed" not in _summary(out), out[-2000:]


@pytest.mark.S01_SEC_87
def test_sr15_print_blocked_under_s_dev_mode_is_skip(tmp_path: Path) -> None:
    """SR-15 (b) dev mode: under ``-s`` the write-through tee still sees the printed BLOCKED -> 1 skipped."""
    r, out = _sr06_child(tmp_path, "c_print_and_return", gate=False, extra=("-s",))
    summary = _summary(out)
    assert r.returncode == 0 and "1 skipped" in summary and "passed" not in summary, out[-2000:]


@pytest.mark.S01_SEC_87
def test_sr15_every_blocked_path_uses_the_helper() -> None:
    """SR-15: BLOCKED has ONE spelling and ONE helper. No test module outside the policy files writes a
    ``BLOCKED`` skip, fail or print itself; every BLOCKED path calls ``report_blocked`` (or uses the
    ``blocked`` marker, which goes through it)."""
    import re

    allowed = {"tests/conftest.py", "tests/revenueos_testlib.py", "tests/revenueos_gate.py", "tests/ci/test_ci_checks.py",
               "tests/ci/test_gate_exclusions.py"}
    rx = re.compile(r"""(pytest\.(skip|fail|exit)|print|\.write)\(\s*f?["'][^"']*BLOCKED""")
    offenders = []
    for path in sorted((REPO / "tests").rglob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if rel in allowed or "/.venv/" in f"/{rel}" or "/fixtures/" in rel:
            continue
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if rx.search(line):
                offenders.append(f"{rel}:{n}")
    assert not offenders, "BLOCKED written outside report_blocked: " + ", ".join(offenders)


# ---------------------------------------------------------------------------
# S01-SEC-83 (Q-84 (PROBE-01)): `probe_` in any production migration fails CI
# ---------------------------------------------------------------------------
PROBE_SCAN = HERE / "check_probe_roles.py"
PROBE_MIGRATIONS = REPO / "tests" / "security" / "fixtures" / "probe_migrations"


@pytest.mark.S01_SEC_83
def test_sec83_production_migrations_have_no_probe_roles() -> None:
    """S01-SEC-83: the repository's migrations (packages/persistence) contain no ``probe_``."""
    r = _run(PROBE_SCAN)
    assert r.returncode == 0, f"probe-role-scan failed (rc={r.returncode}):\n{r.stdout}{r.stderr}"
    assert "0 finding(s)" in r.stdout and " 0 file(s)" not in r.stdout


@pytest.mark.S01_SEC_83
def test_sec83_self_test_every_fixture_is_named() -> None:
    """S01-SEC-83 self-test: ``CREATE ROLE probe_x``, ``"PROBE_" "x"`` and a word split across string
    literals each make the scan exit 1 and are named; an empty directory exits 2 (never vacuous)."""
    files = sorted(p.name for p in PROBE_MIGRATIONS.iterdir() if p.is_file())
    assert len(files) >= 3, files
    r = _run(PROBE_SCAN, "--migrations-dir", str(PROBE_MIGRATIONS))
    assert r.returncode == 1, r.stdout + r.stderr
    for name in files:
        assert name in r.stdout, f"{name} not reported\n{r.stdout}"
    assert "probe_ (split)" in r.stdout, "pass 2 (quotes/whitespace removed) never fired"


@pytest.mark.S01_SEC_83
def test_sec83_scan_of_nothing_fails(tmp_path: Path) -> None:
    (tmp_path / "migrations").mkdir()
    r = _run(PROBE_SCAN, "--migrations-dir", str(tmp_path / "migrations"))
    assert r.returncode == 2, r.stdout + r.stderr


# ---------------------------------------------------------------------------
# S01-SEC-86(d): DSN variable names outside tests/ are the role-named ones: three from S01, two
# from S02 (owner ruling D-27, S02-ratified section 5), one from S03 (D-53) and one from S04 (D-61)
# ---------------------------------------------------------------------------
ROLE_DSN_NAMES = {
    "REVENUEOS_APP_DATABASE_URL",
    "REVENUEOS_MIGRATION_DATABASE_URL",
    "REVENUEOS_INSPECTOR_DATABASE_URL",
    "REVENUEOS_RELAY_DATABASE_URL",
    "REVENUEOS_PURGE_DATABASE_URL",
    "REVENUEOS_MONITOR_DATABASE_URL",  # S03-ratified section 2 (D-53)
    "REVENUEOS_AGENT_DATABASE_URL",  # S04-ratified section 2.1 (D-61)
}
# A line that names another DSN variable only to say it is refused, retired or ignored is allowed.
DSN_CONTEXT_OK = ("ignored", "retired", "refus", "not an alias", "no alias", "rejected")


def scan_dsn_names(root: Path, rels: list[str]) -> list[str]:
    import re

    rx = re.compile(r"\bREVENUEOS_[A-Z0-9_]*DATABASE_URL\b")
    offenders = []
    for rel in rels:
        path = root / rel
        if not path.is_file() or "__pycache__" in rel or "/.mypy_cache/" in f"/{rel}":
            continue
        for lineno, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            for name in set(rx.findall(line)) - ROLE_DSN_NAMES:
                if not any(w in line.lower() for w in DSN_CONTEXT_OK):
                    offenders.append(f"{rel}:{lineno}: {name}")
    return offenders


@pytest.mark.S01_SEC_86
def test_sec86d_only_role_named_dsn_variables_outside_tests() -> None:
    """S01-SEC-86(d): apps/, packages/, infra/, .github/ and the Makefile name no DSN variable other than
    the seven role-named ones, except on a line that documents it as ignored/retired/refused."""
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
         "apps", "packages", "infra", ".github", "Makefile"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    rels = sorted({p for p in out.split("\0") if p})
    assert rels, "nothing to scan"
    offenders = scan_dsn_names(REPO, rels)
    assert not offenders, "non-role-named DSN variables: " + "; ".join(offenders)


@pytest.mark.S01_SEC_86
def test_sec86d_self_test(tmp_path: Path) -> None:
    """Self-test: a retired name and an invented ``*DATABASE_URL`` are reported; documentation that a
    name is ignored, and the three role names, are not. Names assembled at run time."""
    retired = "REVENUEOS_" + "TEST_DATABASE_URL"
    invented = "REVENUEOS_" + "READONLY_DATABASE_URL"
    (tmp_path / "bad.py").write_text(f'url = os.environ["{retired}"]\nother = os.environ.get("{invented}")\n')
    (tmp_path / "ok.py").write_text(
        f'# {retired} is ignored (retired, no alias)\nurl = os.environ["REVENUEOS_APP_DATABASE_URL"]\n'
    )
    got = scan_dsn_names(tmp_path, ["bad.py", "ok.py"])
    assert got == [f"bad.py:1: {retired}", f"bad.py:2: {invented}"], got


# ---------------------------------------------------------------------------
# S01-SEC-85 (Q-83 (ADR 1)): history-secret baseline lint (read-only; Platform owns the baseline and the scan)
# ---------------------------------------------------------------------------
@pytest.mark.S01_SEC_85
def test_sec85_history_baseline_is_exactly_12_fingerprints() -> None:
    """S01-SEC-85 (static part): ``.gitleaks-baseline.json`` holds exactly the 12 known findings, each
    identified by a unique fingerprint ``<commit>:<file>:<rule>:<line>`` that matches its own fields, with
    no secret values stored. The "any NEW finding fails" part needs gitleaks on full history
    (``make scan-secrets``, Platform, CI job ``secret-scan``); it is not run here."""
    import json

    path = REPO / ".gitleaks-baseline.json"
    if not path.is_file():
        report_blocked("no .gitleaks-baseline.json in the working tree (Platform deliverable, S01-SEC-85)")
    entries = json.loads(path.read_text())
    assert isinstance(entries, list) and len(entries) == 12, f"expected 12 baseline findings, got {len(entries)}"
    fps = [e.get("Fingerprint") for e in entries]
    assert len(set(fps)) == 12, "duplicate fingerprints"
    for e in entries:
        assert e["Fingerprint"] == f"{e['Commit']}:{e['File']}:{e['RuleID']}:{e['StartLine']}", e["Fingerprint"]
        for k in ("Secret", "Match"):
            assert not e.get(k), f"baseline entry stores a {k} value: {e['Fingerprint']}"


# ---------------------------------------------------------------------------
# S01-SEC-22 (A-07, D-05): tenant context only via set_config('app.tenant_id', <bind>, true)
# ---------------------------------------------------------------------------
TENANT_SCAN = HERE / "check_tenant_context.py"
TENANT_BAD = REPO / "tests" / "security" / "fixtures" / "tenant_context_bad"
TENANT_GOOD = REPO / "tests" / "security" / "fixtures" / "tenant_context_good"


@pytest.mark.S01_SEC_22
def test_sec22_application_sets_tenant_context_safely() -> None:
    """S01-SEC-22: every app.tenant_id write in apps/ and packages/ (tests excluded) is
    set_config('app.tenant_id', <bind parameter>, true); reads use current_setting(..., true)."""
    r = _run(TENANT_SCAN)
    assert r.returncode == 0, f"tenant-context-scan failed (rc={r.returncode}):\n{r.stdout}{r.stderr}"
    assert "0 finding(s)" in r.stdout


@pytest.mark.S01_SEC_22
def test_sec22_self_test_every_fixture_is_named() -> None:
    """S01-SEC-22 self-test: SET, SET SESSION, SET LOCAL with an f-string, set_config(..., false), and
    %-/f-string/.format()-interpolated tenant ids each make the scan exit 1 and are named; the good
    fixture (bind parameter + true, current_setting read) passes; an empty tree exits 2."""
    files = sorted(p.name for p in TENANT_BAD.iterdir() if p.is_file())
    assert len(files) >= 7, files
    r = _run(TENANT_SCAN, str(TENANT_BAD))
    assert r.returncode == 1, r.stdout + r.stderr
    for name in files:
        assert name in r.stdout, f"{name} not reported\n{r.stdout}"
    r = _run(TENANT_SCAN, str(TENANT_GOOD))
    assert r.returncode == 0 and "0 finding(s)" in r.stdout, r.stdout + r.stderr


@pytest.mark.S01_SEC_22
def test_sec22_scan_of_nothing_fails(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n")
    r = _run(TENANT_SCAN, str(tmp_path))
    assert r.returncode == 2, r.stdout + r.stderr
