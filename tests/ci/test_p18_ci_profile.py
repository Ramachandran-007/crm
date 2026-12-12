"""S01-SEC-68 P18, CI part (Q-88 (BE-Q3), S01-ratified §8.4): there is no ``ci`` profile. The boot case
(``REVENUEOS_ENV=ci`` -> ``unknown_profile``) is ``tests/security/test_profile_safety.py::test_p18_ci_is_an_unknown_profile``.
This file is the static half: no workflow, Makefile or infra script ever selects ``ci``, every Makefile
recipe and gate script line that runs a test suite or the API on the test DB passes ``--profile test``, and
the wrapper refuses any other profile (run here, it exits before reading any file).

Repository only; no Docker, no DB.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.ci_check, pytest.mark.S01_SEC_68]

CI_PROFILE = re.compile(r"""REVENUEOS_ENV\s*[=:]\s*["']?ci\b|--profile[ =]["']?ci\b""", re.I)


def _sources() -> list[Path]:
    files = [*sorted((ROOT / ".github" / "workflows").glob("*.y*ml")), ROOT / "Makefile"]
    files += sorted(p for p in (ROOT / "infra").rglob("*") if p.is_file() and p.suffix in (".sh", ".yml", ".yaml", ".example"))
    return [f for f in files if f.is_file()]


def test_p18_no_ci_profile_anywhere() -> None:
    files = _sources()
    assert any(f.name == "Makefile" for f in files) and any(".github" in f.parts for f in files), files
    hits = [f"{f.relative_to(ROOT)}:{i}" for f in files for i, line in enumerate(f.read_text().splitlines(), 1)
            if CI_PROFILE.search(line)]
    assert hits == [], f"a 'ci' profile is selected (Q-88 (BE-Q3): CI uses REVENUEOS_ENV=test): {hits}"


def test_p18_detector_self_test() -> None:
    for bad in ("REVENUEOS_ENV=ci", "REVENUEOS_ENV: ci", "REVENUEOS_ENV: 'ci'", "--profile ci", "--profile=ci"):
        assert CI_PROFILE.search(bad), bad
    for good in ("REVENUEOS_ENV=test", "--profile test", "REVENUEOS_ENV=circle", "--profile city"):
        assert not CI_PROFILE.search(good), good


def _logical_lines(text: str) -> list[str]:
    return [chunk.replace("\\\n", " ") for chunk in re.split(r"(?<!\\)\n", text)]


def test_p18_makefile_suite_runs_on_the_test_db_use_profile_test() -> None:
    """Every Makefile logical line that sends a test suite or the API to the TEST database through the
    wrapper (``--db test``) also passes ``--profile test``."""
    lines = [ln for ln in _logical_lines((ROOT / "Makefile").read_text())
             if "--db test" in ln and ("pytest" in ln or "revenueos-api" in ln)]
    assert lines, "Makefile: no --db test suite line found; the check would be vacuous"
    bad = [ln.strip()[:160] for ln in lines if "--profile test" not in ln]
    assert bad == [], f"Makefile: --db test without --profile test: {bad}"


def test_p18_gate_script_runs_everything_with_profile_test() -> None:
    """``infra/local/gate-a07.sh`` defines one wrapper prefix ``RUN`` with ``--profile test`` and starts the
    API and the A-07 rows only through it (no other run-with-env.sh invocation)."""
    text = (ROOT / "infra/local/gate-a07.sh").read_text()
    code = [ln for ln in _logical_lines(text) if not ln.lstrip().startswith("#")]
    defs = [ln.strip() for ln in code if re.match(r"\s*RUN=", ln)]
    assert defs == ['RUN="infra/local/run-with-env.sh --stack gate --db test --profile test"'], defs
    assert [ln for ln in code if "run-with-env.sh" in ln and not re.match(r"\s*RUN=", ln)] == []
    users = [ln for ln in code if ("pytest" in ln or "revenueos-api" in ln) and "$RUN" in ln]
    assert len(users) >= 2, "expected the API start and the A-07 pytest run to go through $RUN"


@pytest.mark.parametrize("profile", ["ci", "production", "staging", "", "Test"])
def test_p18_wrapper_refuses_other_profiles(profile) -> None:
    p = subprocess.run(["bash", str(ROOT / "infra/local/run-with-env.sh"), "--profile", profile, "true"],
                       capture_output=True, text=True, timeout=30, cwd=ROOT)
    assert p.returncode != 0, (p.returncode, p.stderr[-200:])
    if profile:  # an empty value is refused earlier by the option parser (`${2:?}`)
        assert "--profile must be local or test" in p.stderr, p.stderr[-200:]
