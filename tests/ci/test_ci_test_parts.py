"""The hosted parts of ``make test`` together run every suite once, and their common job cannot be green without them.

The names of the required jobs are written out here: the ruleset of ``main`` knows them by these words.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check]

REPO = Path(__file__).resolve().parents[2]
CI = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
MAKEFILE = (REPO / "Makefile").read_text(encoding="utf-8")
JOBS = {j.partition(":")[0]: j for j in re.split(r"(?m)^  (?=[a-z0-9-]+:$)", CI.partition("\njobs:\n")[2])[1:]}
SUITES = re.search(r"(?m)^ALL_SUITES := (.+)$", MAKEFILE)[1].split()
PARTS = dict(re.findall(r"(?m)^ +- part: (\S+)\n +suites: (.+)$", JOBS["db-tests-part"]))


def test_the_job_names_the_ruleset_knows_are_unchanged() -> None:
    names = {job: re.search(r"(?m)^    name: (.+)$", text)[1] for job, text in JOBS.items()}
    assert names == {
        "static": "lint, typecheck, pin-check, CI rows",
        "secret-scan": "secret-scan (gitleaks; working tree incl. docs/** + full history vs ADR 1 baseline)",
        "dependency-audit": "dependency-audit + SBOM",
        "db-tests-part": "suites (${{ matrix.part }}) + superuser-use audit",
        "db-tests": "all suites on the digest-pinned PostgreSQL + superuser-use audit",
        "a07-gate": "A-07 gate (blank DB, migrate, seed, inspector, API, S01-SEC-01..08, audit)",
        "gate-s01": "S01 gate G1-G3 (blank gate DB, migrate, seed, inspector, API, full QA suite in gate mode, SRQ-1 EXCLUDED, audit)",
        "gate-fi": "S01 gate G4 (failure injection 5/5 + Q-100 SRQ-3 on the throwaway stack)",
        "gate-fi-s03": "S03 gate (kill tests W1-W12, outage and monitor rows on the throwaway stack)",
        "gate-fi-s04": "S04 gate (crash and race tests of the model call on the throwaway stack)",
    }


def test_every_suite_is_in_exactly_one_part() -> None:
    assert len(PARTS) == 4 and sorted(" ".join(PARTS.values()).split()) == sorted(SUITES) and len(set(SUITES)) == 9
    database = next(s.split() for s in PARTS.values() if "api" in s.split())
    assert "persistence" in database, "the persistence suite creates the tables that the API suite needs"


def test_each_part_starts_a_stack_runs_its_suites_and_audits_the_whole_log() -> None:
    job = JOBS["db-tests-part"]
    runs = re.findall(r"(?m)^        run: (make .+)$", job)
    assert runs == ["make bootstrap", "make up STACK=gate", 'make test STACK=gate SUITES="${{ matrix.suites }}"', "make audit-superuser STACK=gate"]
    assert re.search(r"(?m)^        if: \$\{\{ !cancelled\(\) \}\}\n        run: make audit-superuser STACK=gate$", job), "the audit runs after a red suite too"
    assert "fail-fast: false" in job and "name: db-tests-artifacts-${{ matrix.part }}" in job
    assert "continue-on-error" not in CI


@pytest.mark.parametrize("result", ["success", "failure", "cancelled", "skipped", ""])
def test_the_common_job_is_green_only_if_every_part_passed(result: str) -> None:
    job = JOBS["db-tests"]
    assert "    needs: [db-tests-part]\n    if: ${{ always() }}\n" in job, "without always() GitHub skips it, which counts as passed"
    assert "PARTS: ${{ needs.db-tests-part.result }}" in job
    script = re.search(r"(?m)^        run: \|\n((?: {10}.+\n?)+)", job)[1]
    r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], env={"PATH": os.environ["PATH"], "PARTS": result},
                       capture_output=True, text=True, timeout=30)
    assert (r.returncode == 0) is (result == "success"), r.stdout + r.stderr


# ---- make test SUITES=... : the real recipe with stand-ins; pytest notes what it was asked to run
RUN = """#!/usr/bin/env bash
if [[ "$1" == compose ]]; then
  case "$*" in *--services*) echo postgres ;; *"ps -q"*) echo 0123456789ab ;; *date*) echo 2026-01-01T00:00:00.000Z ;; esac; exit 0
fi
dsns=""
while [[ "$1" == --* ]]; do [[ "$1" != --dsns ]] || dsns="$2"; shift 2; done
case "$1" in infra/local/*) echo "operator $2" >>calls; exit 0 ;; env) shift ;; esac
STUB_DSNS="$dsns" exec "$@"
"""
PYTEST = """#!/usr/bin/env bash
for a in "$@"; do case "$a" in --junitxml=*) name="${a##*/}"; name="${name%-junit.xml}"; name="${name/s01/qa}" ;; esac; done
echo "$name ${STUB_DSNS:-}" >>calls
[[ "$name" != "${STUB_RED:-}" ]]
"""
PYTHON = '#!/bin/sh\necho "connect $STUB_DSNS" >>calls\n[ "${STUB_RED:-}" != connect ]\n'
MIGRATE = '#!/bin/sh\necho "migrate $* $STUB_DSNS" >>calls\necho "$STUB_AT"\n[ "$STUB_AT" != error ]\n'


def _make_test(root: Path, *args: str, **env: str) -> tuple[int, str, list[str]]:
    files = {"run": RUN, "venv/python": PYTHON, "venv/pytest": PYTEST, "tests/.venv/bin/pytest": PYTEST, "bin/docker": "#!/bin/sh\n",
             "venv/revenueos-migrate": MIGRATE, "infra/local/.env": "", "apps/api/tests/test_a.py": "", "packages/orchestrator/tests/test_a.py": ""}
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
        (root / name).chmod(0o755)
    r = subprocess.run(["make", "-f", str(REPO / "Makefile"), "test", "STACK=gate", "RUN=./run", "VENV=venv", *args], cwd=root,
                       env={"PATH": f"{root / 'bin'}:{os.environ['PATH']}", **env}, capture_output=True, text=True, timeout=60)
    calls = root / "calls"
    return r.returncode, r.stdout + r.stderr, calls.read_text(encoding="utf-8").splitlines() if calls.is_file() else []


BEFORE, AFTER = ["operator before-migration"] * 3, ["operator after-migration"] * 3  # s02, s03, s04
DATABASE = [*BEFORE, "contracts ", "persistence app,migration", *AFTER, "api app,migration"]
REST = {"workers": ["workers none"], "orchestrator": ["orchestrator none"], "usage": ["usage none"],
        "policy": ["policy none"], "agents": ["agents none"], "qa": ["qa none"]}


def test_without_a_choice_every_suite_runs_as_before(tmp_path: Path) -> None:
    code, out, calls = _make_test(tmp_path)
    assert (code, calls) == (0, [*DATABASE, *(line for lines in REST.values() for line in lines)]), out
    assert out.endswith("make test: all suites passed\n"), out


@pytest.mark.parametrize("part", PARTS)
def test_the_parts_run_what_one_run_would(tmp_path: Path, part: str) -> None:
    code, out, calls = _make_test(tmp_path, f"SUITES={PARTS[part]}")
    suites = PARTS[part].split()
    # Without a database suite one connection as the app role is the positive control of the audit.
    want = DATABASE if "persistence" in suites else [*(line for s in suites for line in REST[s]), "connect app"]
    assert (code, calls) == (0, want) and out.endswith(f"make test: passed: {PARTS[part]} \n"), out


@pytest.mark.parametrize("red", [*SUITES, "connect"])
def test_one_red_suite_makes_its_part_red_and_the_others_still_run(tmp_path: Path, red: str) -> None:
    suites = next((s for s in PARTS.values() if red in s.split()), "workers")
    code, out, calls = _make_test(tmp_path, f"SUITES={suites}", STUB_RED=red)
    assert code != 0 and "FAILED suites: " in out and "passed:" not in out.splitlines()[-1], out
    assert [c.split()[0] for c in calls if c.split()[0] in SUITES] == suites.split()


@pytest.mark.parametrize("at", ["", "0004", "error"], ids=["blank", "older", "error"])
@pytest.mark.parametrize("suites", ["api", "contracts api workers"])
def test_the_api_suite_alone_needs_a_migrated_database(tmp_path: Path, suites: str, at: str) -> None:
    """One line and a stop, not one error for each database test."""
    code, out, calls = _make_test(tmp_path, f"SUITES={suites}", STUB_AT=at)
    assert code == 2 and calls == ["migrate current migration"] and not (tmp_path / "build").exists(), out
    said = [line for line in out.splitlines() if line.startswith("make test: STOPPED, nothing was run: ")]  # make shows the recipe too
    assert len(said) == 1 and "'make migrate STACK=gate DB=test'" in said[0], out


@pytest.mark.parametrize(("suites", "at"), [("api", "0005 (head)"), ("persistence api", "")], ids=["migrated", "with persistence"])
def test_the_api_suite_runs_on_a_migrated_database(tmp_path: Path, suites: str, at: str) -> None:
    code, out, calls = _make_test(tmp_path, f"SUITES={suites}", STUB_AT=at)
    assert code == 0 and calls[-1] == "api app,migration" and ("migrate current migration" in calls) is bool(at), out


@pytest.mark.parametrize("suites", ["worker", "contracts wokers", "*", "", " "])
def test_an_unknown_or_empty_choice_is_refused_before_anything_runs(tmp_path: Path, suites: str) -> None:
    code, out, calls = _make_test(tmp_path, f"SUITES={suites}")
    assert code == 2 and "known: contracts persistence api workers orchestrator usage policy agents qa" in out and calls == [], out
