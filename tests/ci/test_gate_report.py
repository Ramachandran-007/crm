"""Self-tests for ``tests/ci/check_gate_report.py``, the result check of ``make gate-s01`` / ``make gate-fi``
(S01-ratified §8.5, §8.6: CI and the local gate use one gate configuration; S01-SEC-80 EXCLUDED, never
passed or failed).

Each case writes a synthetic JUnit XML (the shape pytest 9.2 emits, xunit2, incl. the conftest's
``EXCLUDED (...)`` skip message) and a synthetic pytest log, then runs the checker. Repository only.
"""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import check_gate_report as cgr  # noqa: E402
import revenueos_gate as rg  # noqa: E402

pytestmark = [pytest.mark.ci_check, pytest.mark.S01_SEC_80, pytest.mark.S01_SEC_87]

EXCL = rg.parse_exclusions(HERE.parent / "gate_exclusions.toml")
IDS = [e.id for e in EXCL.entries]
FI_MODULES = sorted(
    p.relative_to(cgr.REPO).as_posix()
    for d in ("tests/failure_injection", "tests/throwaway")
    for p in (cgr.REPO / d).rglob("test_*.py")
)


def _main(argv: list[str]) -> tuple[int, str]:
    """Run the checker with its output kept OFF the test's stdout/stderr (it legitimately prints
    ``BLOCKED`` reasons, which the root conftest would treat as a BLOCKED report, SR-15)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = cgr.main(argv)
    return rc, buf.getvalue()


def _split(nodeid: str) -> tuple[str, str]:
    mod, name = nodeid.split("::", 1)
    return mod.removesuffix(".py").replace("/", "."), name


def _excluded_msg(e: rg.Exclusion) -> str:
    return f"EXCLUDED ({e.row.split()[0]}, {e.ruling}): BLOCKED: {e.blocked_reason}"


def _junit(cases: list[tuple[str, str, str]]) -> str:
    """cases: (nodeid, outcome passed|skipped|failure|error, message)."""
    counts = {"failure": 0, "error": 0, "skipped": 0}
    body = []
    for nid, outcome, msg in cases:
        cls, name = _split(nid)
        attrs = f"classname={quoteattr(cls)} name={quoteattr(name)} time=\"0.001\""
        if outcome == "passed":
            body.append(f"<testcase {attrs}/>")
        else:
            counts[outcome] += 1
            body.append(f"<testcase {attrs}><{outcome} type=\"pytest.skip\" message={quoteattr(msg)}>x</{outcome}></testcase>")
    return (
        '<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">'
        f'<testsuite name="revenueos-s01-gate" errors="{counts["error"]}" failures="{counts["failure"]}" '
        f'skipped="{counts["skipped"]}" tests="{len(cases)}">' + "".join(body) + "</testsuite></testsuites>"
    )


def _log(summary: str, listed: list[str] | None = None, count: int | None = None, sha: str | None = None) -> str:
    listed = IDS if listed is None else listed
    lines = [
        "=== gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5): EXCLUDED, never passed ===",
        f"file: /repo/tests/gate_exclusions.toml sha256={EXCL.sha256 if sha is None else sha}",
        f"EXCLUDED: {len(listed) if count is None else count}",
        *[f"EXCLUDED {i}\n    row: x" for i in listed],
        "=========================== short test summary info ============================",
        f"================= {summary} in 228.73s (0:03:48) =================",
        "probe-role teardown: probe_roles_remaining=0",
    ]
    return "\n".join(lines) + "\n"


PASSING = [("tests/ci/test_x.py::test_a", "passed", ""), ("tests/security/test_y.py::test_b[p-1]", "passed", "")]


def _good_cases() -> list[tuple[str, str, str]]:
    return [*PASSING, *((e.id, "skipped", _excluded_msg(e)) for e in EXCL.entries)]


def _s01(tmp_path: Path, cases, log: str) -> tuple[int, str]:
    j, lg, rep = tmp_path / "j.xml", tmp_path / "p.log", tmp_path / "report.txt"
    j.write_text(_junit(cases))
    lg.write_text(log)
    rc, out = _main(["s01", "--junit", str(j), "--log", str(lg), "--report", str(rep)])
    return rc, out + (rep.read_text() if rep.exists() else "")


def test_s01_clean_run_passes_and_reports_exactly_the_excluded_ids(tmp_path: Path) -> None:
    rc, out = _s01(tmp_path, _good_cases(), _log("2 passed, 3 excluded"))
    assert rc == 0, out[-2000:]
    report = (tmp_path / "report.txt").read_text()
    for i in IDS:
        assert report.count(f"EXCLUDED {i}\n") == 1 and out.count(f"EXCLUDED {i}\n") == 2  # printed + report
    assert "passed: 2   EXCLUDED: 3" in report and "check-gate-report [s01]: OK" in out


def test_s01_warnings_part_is_ignored(tmp_path: Path) -> None:
    assert _s01(tmp_path, _good_cases(), _log("2 passed, 3 excluded, 4 warnings"))[0] == 0


def _mut_case(nid: str, outcome: str, msg: str = ""):
    return [c if c[0] != nid else (nid, outcome, msg) for c in _good_cases()]


@pytest.mark.parametrize(
    "cases,summary,why",
    [
        (_mut_case(IDS[0], "passed"), "3 passed, 2 excluded", "excluded id recorded as passed"),
        (_mut_case(IDS[1], "failure", "BLOCKED: no edge"), "2 passed, 2 excluded, 1 failed", "excluded id failed"),
        (_mut_case(IDS[2], "skipped", "BLOCKED: no edge in S01"), "2 passed, 3 excluded", "plain skip, not EXCLUDED"),
        (_mut_case(IDS[2], "skipped", "EXCLUDED (S01-SEC-80, x): BLOCKED: another reason"), "2 passed, 3 excluded",
         "EXCLUDED with another reason"),
        ([c for c in _good_cases() if c[0] != IDS[0]], "2 passed, 2 excluded", "excluded id missing"),
        ([*_good_cases(), ("tests/x/test_z.py::test_s", "skipped", "EXCLUDED (S01-SEC-80, x): BLOCKED: y")],
         "2 passed, 4 excluded", "a fourth, unlisted skip"),
        ([*_good_cases(), ("tests/x/test_z.py::test_f", "failure", "assert 0")], "2 passed, 3 excluded, 1 failed",
         "a failure"),
        ([*_good_cases(), ("tests/x/test_z.py::test_e", "error", "boom")], "2 passed, 3 excluded, 1 error", "an error"),
        ([c for c in _good_cases() if c[1] != "passed"], "3 excluded", "nothing passed (vacuous)"),
    ],
    ids=["excluded-passed", "excluded-failed", "excluded-plain-skip", "excluded-other-reason", "excluded-missing",
         "extra-skip", "failure", "error", "vacuous"],
)
def test_s01_bad_junit_fails(tmp_path: Path, cases, summary: str, why: str) -> None:
    assert _s01(tmp_path, cases, _log(summary))[0] == 1, why


@pytest.mark.parametrize(
    "log,why",
    [
        (_log("2 passed, 3 excluded, 1 skipped"), "summary has a skip"),
        (_log("3 passed, 3 excluded"), "summary disagrees with the JUnit"),
        (_log("2 passed, 3 excluded, 1 deselected"), "deselection"),
        (_log("2 passed, 3 excluded", listed=IDS[:2]), "EXCLUDED section misses an id"),
        (_log("2 passed, 3 excluded", listed=[*IDS[:2], "tests/x/test_z.py::test_s"]), "EXCLUDED section other id"),
        (_log("2 passed, 3 excluded", count=2), "EXCLUDED count wrong"),
        (_log("2 passed, 3 excluded", sha="0" * 64), "another exclusion file"),
        ("no summary at all\n", "no summary"),
    ],
    ids=["skip", "mismatch", "deselected", "section-missing-id", "section-other-id", "count", "sha", "no-summary"],
)
def test_s01_bad_log_fails(tmp_path: Path, log: str, why: str) -> None:
    assert _s01(tmp_path, _good_cases(), log)[0] == 1, why


def test_unreadable_junit_is_exit_2(tmp_path: Path) -> None:
    (tmp_path / "j.xml").write_text("<testsuites")
    (tmp_path / "p.log").write_text(_log("2 passed, 3 excluded"))
    assert _main(["s01", "--junit", str(tmp_path / "j.xml"), "--log", str(tmp_path / "p.log")])[0] == 2


def _fi(tmp_path: Path, cases, summary: str) -> int:
    (tmp_path / "j.xml").write_text(_junit(cases))
    (tmp_path / "p.log").write_text(f"======== {summary} in 22.77s ========\n")
    return _main(["fi", "--junit", str(tmp_path / "j.xml"), "--log", str(tmp_path / "p.log"),
                  "--require-module", "tests/failure_injection", "--require-module", "tests/throwaway"])[0]


FI_GOOD = [(f"{m}::test_one", "passed", "") for m in FI_MODULES]


def test_fi_modules_exist() -> None:
    assert len(FI_MODULES) >= 4, FI_MODULES  # 3 failure-injection modules + the Q-100 (SRQ-3) module


def test_fi_clean_run_passes(tmp_path: Path) -> None:
    assert _fi(tmp_path, FI_GOOD, f"{len(FI_GOOD)} passed") == 0


@pytest.mark.parametrize(
    "cases,summary,why",
    [
        (FI_GOOD[1:], f"{len(FI_GOOD) - 1} passed", "a required module did not run"),
        ([*FI_GOOD, ("tests/throwaway/test_srq3_indirect_superuser.py::test_s", "skipped", "x")],
         f"{len(FI_GOOD)} passed, 1 skipped", "a skip"),
        ([*FI_GOOD, (IDS[0], "skipped", _excluded_msg(EXCL.entries[0]))], f"{len(FI_GOOD)} passed, 1 excluded",
         "something EXCLUDED in the FI run"),
        ([*FI_GOOD, ("tests/failure_injection/test_db_outage.py::test_f", "failure", "x")],
         f"{len(FI_GOOD)} passed, 1 failed", "a failure"),
        (FI_GOOD, f"{len(FI_GOOD) + 1} passed", "summary disagrees with the JUnit"),
    ],
    ids=["module-missing", "skip", "excluded", "failure", "mismatch"],
)
def test_fi_bad_run_fails(tmp_path: Path, cases, summary: str, why: str) -> None:
    assert _fi(tmp_path, cases, summary) == 1, why
