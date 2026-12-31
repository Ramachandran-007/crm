"""Self-tests for ``tests/ci/check_gate_report.py``, the result check of ``make gate-s01`` / ``make gate-fi``
(S01-ratified §8.5, §8.6: CI and the local gate use one gate configuration; S01-SEC-80 EXCLUDED, never
passed or failed).

Each case writes a synthetic JUnit XML (the shape pytest 9.2 emits, xunit2, incl. the conftest's
``EXCLUDED (...)`` skip message) and a synthetic pytest log, then runs the checker. Repository only.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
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
_real_pending_problems = cgr.pending_problems


@pytest.fixture(autouse=True)
def _one_mistake_is_one_failure(monkeypatch) -> None:
    """A new module or a wrong name in the real tree fails the two tests that are about the tree, not every test of a made-up report."""
    monkeypatch.setattr(cgr, "fi_modules_on_disk", lambda: sorted({m for part in cgr.FI_PARTS.values() for m in part}))
    monkeypatch.setattr(cgr, "pending_problems", lambda repo: [] if repo == cgr.REPO else _real_pending_problems(repo))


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


# The REAL shape of the s01 gate run: PASSED testcases per module, read from the reviewed run's JUnit
# (S01_SECURITY_REVIEW §12.3 R3: `1273 passed, 3 excluded`, 38 modules), with this module at its current
# 65 testcases, so the sum equalled S01_MIN_PASSED (1286; ruling §12.5(1), C1). S02 widened four of these
# modules and added 14, so the sum and the floor became 1706 in 52 modules; the fi floor
# (SR-105) adds 8 testcases here and row S02-SEC-37 adds 1 to test_s02_tenant.py (1715); D-52 adds
# 6 to test_gate_exclusions.py (1721) and SR-106 adds 34 there (1755);
# S02-T14 adds 3 to test_s02_units.py (1758); SR-108 adds 27 to test_gate_exclusions.py and SR-114 the module
# test_demo_s02.py with 9 (1794); SR-125 adds 3 there (1797 in 53 modules);
# S03 adds 564, with six modules (see the derivation in check_gate_report.py): 2361 in 59 modules;
# SR-131 and the parts of the hosted job add 96, with two modules: 2457 in 61 modules;
# the S04 skeleton adds 115, with one module: 2572 in 62 modules;
# A10 with SR-141, D-67 and the first tests of S04 add 567, with two modules: 3139 in 64 modules;
# the decision about a tool and three smaller additions add 158, with one module: 3297 in 65 modules;
# the operator steps of the agent role, SR-144 and the pending files add 32, the one-writer check 35: 3364 in 65 modules;
# the histories and patch names of S04 add 84: 3448 in 65 modules;
# the module test_demo_s04.py adds 29: 3477 in 66 modules; who may run a step on the local stack adds 11: 3488;
# the module test_local_stack_guard.py adds 108 and the make-worker tests 2: 3598 in 67 modules;
# the module test_upgrade_local.py adds 25: 3623 in 68 modules; the parts of the database suites, 0005 and two source
# checks add 13: 3636 in 68 modules; the module test_scratch_identity.py adds 3: 3639 in 69 modules; SR-153 adds 105 with the module test_shared_rows.py: 3744 in 70 modules; J-12 adds 2: 3746;
# the module test_token_renewal.py adds 5: now 3751 in 71 modules. The SEC-79
# compensating testcases carry their real node ids (14 = all 10 of test_input_limits.py + the 4 named
# test_error_precedence.py cases); every other testcase gets a synthetic name in its real module.
REAL_SHAPE: dict[str, int] = {
    "tests/acceptance/test_auth_and_tenancy.py": 23,
    "tests/acceptance/test_concurrency.py": 2,
    "tests/acceptance/test_error_precedence.py": 26,
    "tests/acceptance/test_goal_create.py": 5,
    "tests/acceptance/test_health_and_seed.py": 4,
    "tests/acceptance/test_idempotency.py": 7,
    "tests/acceptance/test_number_rule.py": 41,
    "tests/acceptance/test_s02_error_precedence.py": 4,
    "tests/acceptance/test_validation.py": 42,
    "tests/ci/test_check_migrations_reviewed.py": 58,
    "tests/ci/test_check_ports.py": 154,
    "tests/ci/test_ci_checks.py": 43,
    "tests/ci/test_ci_test_parts.py": 36,
    "tests/ci/test_fi_stack_refusals.py": 236,
    "tests/ci/test_demo_s02.py": 24,  # 9 until SR-125; 12 until the demo had its own Temporal (S03)
    "tests/ci/test_demo_s03.py": 24,
    "tests/ci/test_demo_s04.py": 29,
    "tests/ci/test_gate_exclusions.py": 154,  # 48 until D-52; 54 until SR-106; 88 until SR-108; 115 until D-58
    "tests/ci/test_gate_report.py": 94,  # 27 at b3a77b9; 52 after SR-30 (§12.3 R3); 65 after SR-35/36; 73 after SR-105; 79 with S03
    "tests/ci/test_local_stack_guard.py": 108,
    "tests/ci/test_p18_ci_profile.py": 12,
    "tests/ci/test_records_guard.py": 53,
    "tests/ci/test_s03_replay.py": 3,
    "tests/ci/test_s03_source_checks.py": 600,
    "tests/ci/test_s04_source_checks.py": 165,
    "tests/ci/test_shared_rows.py": 79,
    "tests/ci/test_upgrade_local.py": 38,
    "tests/contract/test_contracts_s01.py": 232,
    "tests/contract/test_contracts_s02.py": 37,
    "tests/contract/test_contracts_s03.py": 12,
    "tests/contract/test_contracts_s04.py": 23,
    "tests/security/test_authn.py": 15,
    "tests/security/test_authz.py": 7,
    "tests/security/test_db_roles.py": 16,
    "tests/security/test_errors.py": 12,
    "tests/security/test_fault_hook.py": 1,
    "tests/security/test_forced_429.py": 5,
    "tests/security/test_health.py": 4,
    "tests/security/test_idempotency.py": 20,
    "tests/security/test_injection.py": 1,
    "tests/security/test_input_limits.py": 10,
    "tests/security/test_inspector_role.py": 2,
    "tests/security/test_internal_error.py": 2,
    "tests/security/test_logging.py": 4,
    "tests/security/test_outbound_disabled.py": 1,
    "tests/security/test_probe_roles.py": 25,
    "tests/security/test_profile_safety.py": 245,
    "tests/security/test_rls.py": 14,
    "tests/security/test_routing.py": 20,
    "tests/security/test_s02_app_role.py": 45,
    "tests/security/test_s02_audit.py": 7,
    "tests/security/test_s02_authz.py": 57,
    "tests/security/test_s02_boot.py": 22,
    "tests/security/test_s02_idempotency.py": 8,
    "tests/security/test_s02_purge.py": 4,
    "tests/security/test_s02_relay_role.py": 20,
    "tests/security/test_s02_tenant.py": 29,
    "tests/security/test_s02_transitions.py": 75,
    "tests/security/test_s03_schema.py": 2,
    "tests/security/test_superuser_guard.py": 13,
    "tests/security/test_tenant.py": 11,
    "tests/security/test_tenant_status.py": 16,
    "tests/security/test_tokens_helper.py": 9,
    "tests/security/test_validation_rules.py": 50,
    "tests/security/unit/test_s02_units.py": 13,
    "tests/security/unit/test_s03_histscan.py": 24,
    "tests/security/unit/test_s04_answers.py": 399,
    "tests/security/unit/test_s04_policy.py": 151,
    "tests/security/unit/test_scratch_identity.py": 3,
    "tests/security/unit/test_token_clock.py": 16,
    "tests/security/unit/test_token_renewal.py": 5,
}
_EP, _IL = "tests/acceptance/test_error_precedence.py", "tests/security/test_input_limits.py"
# The testcases the compensating_control field names (as the reviewed run's JUnit has them).
SEC79_NAMED = [
    f"{_IL}::test_limit_counts_bytes_read",
    f"{_EP}::test_row1b_413_streaming[chunked-no-content-length]",
    f"{_EP}::test_row1b_413_streaming[chunked-lying-content-length-10]",
    f"{_EP}::test_row1_413_beats_415",
    f"{_EP}::test_n2_413_beats_401",
]
# The other 9 testcases of test_input_limits.py (all S01-SEC-79 / §4.10 rows, real names).
SEC79_MODULE_REST = [
    f"{_IL}::test_body_limit_boundary",
    f"{_IL}::test_limit_before_parse",
    f"{_IL}::test_jcs_rejections",
    *(f"{_IL}::test_content_type[{p}]" for p in ("text-plain", "form", "multipart", "missing", "json-patch")),
    f"{_IL}::test_content_type_control_charset",
]
SEC79_ALL = SEC79_NAMED + SEC79_MODULE_REST  # the 14 testcases the reviewer's probe P9 removed


def _passing() -> list[tuple[str, str, str]]:
    """REAL_SHAPE as PASSED testcases, plus one pass for any module added since (it is required too)."""
    named = {m: [n for n in SEC79_ALL if n.startswith(m + "::")] for m in REAL_SHAPE}
    out: list[tuple[str, str, str]] = []
    for mod, n in REAL_SHAPE.items():
        ids = named[mod] + [f"{mod}::test_shape_{i}" for i in range(n - len(named[mod]))]
        out += [(i, "passed", "") for i in ids]
    for mod in cgr.s01_required_modules():
        if mod not in REAL_SHAPE:
            out.append((f"{mod}::test_shape_new", "passed", ""))
    return out


PASSING = _passing()
P = len(PASSING)  # == S01_MIN_PASSED while no module was added since the reviewed run


def _good_cases() -> list[tuple[str, str, str]]:
    return [*PASSING, *((e.id, "skipped", _excluded_msg(e)) for e in EXCL.entries)]


def _s01(tmp_path: Path, cases, log: str) -> tuple[int, str]:
    j, lg, rep = tmp_path / "j.xml", tmp_path / "p.log", tmp_path / "report.txt"
    j.write_text(_junit(cases))
    lg.write_text(log)
    rc, out = _main(["s01", "--junit", str(j), "--log", str(lg), "--report", str(rep)])
    return rc, out + (rep.read_text() if rep.exists() else "")


def test_s01_clean_run_passes_and_reports_exactly_the_excluded_ids(tmp_path: Path) -> None:
    rc, out = _s01(tmp_path, _good_cases(), _log(f"{P} passed, 3 excluded"))
    assert rc == 0, out[-2000:]
    report = (tmp_path / "report.txt").read_text()
    for i in IDS:
        assert report.count(f"EXCLUDED {i}\n") == 1 and out.count(f"EXCLUDED {i}\n") == 2  # printed + report
    assert f"passed: {P}   EXCLUDED: 3" in report and "check-gate-report [s01]: OK" in out


def test_s01_warnings_part_is_ignored(tmp_path: Path) -> None:
    assert _s01(tmp_path, _good_cases(), _log(f"{P} passed, 3 excluded, 4 warnings"))[0] == 0


def _mut_case(nid: str, outcome: str, msg: str = ""):
    return [c if c[0] != nid else (nid, outcome, msg) for c in _good_cases()]


@pytest.mark.parametrize(
    "cases,summary,why",
    [
        (_mut_case(IDS[0], "passed"), f"{P + 1} passed, 2 excluded", "excluded id recorded as passed"),
        (_mut_case(IDS[1], "failure", "BLOCKED: no edge"), f"{P} passed, 2 excluded, 1 failed", "excluded id failed"),
        (_mut_case(IDS[2], "skipped", "BLOCKED: no edge in S01"), f"{P} passed, 3 excluded", "plain skip, not EXCLUDED"),
        (_mut_case(IDS[2], "skipped", "EXCLUDED (S01-SEC-80, x): BLOCKED: another reason"), f"{P} passed, 3 excluded",
         "EXCLUDED with another reason"),
        ([c for c in _good_cases() if c[0] != IDS[0]], f"{P} passed, 2 excluded", "excluded id missing"),
        ([*_good_cases(), ("tests/x/test_z.py::test_s", "skipped", "EXCLUDED (S01-SEC-80, x): BLOCKED: y")],
         f"{P} passed, 4 excluded", "a fourth, unlisted skip"),
        ([*_good_cases(), ("tests/x/test_z.py::test_f", "failure", "assert 0")], f"{P} passed, 3 excluded, 1 failed",
         "a failure"),
        ([*_good_cases(), ("tests/x/test_z.py::test_e", "error", "boom")], f"{P} passed, 3 excluded, 1 error", "an error"),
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
        (_log(f"{P} passed, 3 excluded, 1 skipped"), "summary has a skip"),
        (_log(f"{P + 1} passed, 3 excluded"), "summary disagrees with the JUnit"),
        (_log(f"{P} passed, 3 excluded, 1 deselected"), "deselection"),
        (_log(f"{P} passed, 3 excluded", listed=IDS[:2]), "EXCLUDED section misses an id"),
        (_log(f"{P} passed, 3 excluded", listed=[*IDS[:2], "tests/x/test_z.py::test_s"]), "EXCLUDED section other id"),
        (_log(f"{P} passed, 3 excluded", count=2), "EXCLUDED count wrong"),
        (_log(f"{P} passed, 3 excluded", sha="0" * 64), "another exclusion file"),
        ("no summary at all\n", "no summary"),
    ],
    ids=["skip", "mismatch", "deselected", "section-missing-id", "section-other-id", "count", "sha", "no-summary"],
)
def test_s01_bad_log_fails(tmp_path: Path, log: str, why: str) -> None:
    assert _s01(tmp_path, _good_cases(), log)[0] == 1, why


# ---- SR-30: the compensating control is bound to THIS run, and a completeness floor -------------------

def _fails(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith("check-gate-report: FAIL: ")]


def _without(cases, drop: set[str], pad_module: str | None = None):
    """``cases`` minus ``drop``; with ``pad_module``, as many synthetic passes are added there, so the passed
    count and every module stay as they were (the failure is then caused by ``drop`` alone)."""
    kept = [c for c in cases if c[0] not in drop]
    if pad_module:
        kept += [(f"{pad_module}::test_pad_{i}", "passed", "") for i in range(len(cases) - len(kept))]
    return kept


def test_real_shape_is_the_reviewed_run_and_the_floor_is_defined_once() -> None:
    assert sum(REAL_SHAPE.values()) == cgr.S01_MIN_PASSED  # C1 / SR-35: the floor IS the reviewed count
    assert sorted(REAL_SHAPE) == sorted(cgr.S01_REQUIRED_MODULES) and len(REAL_SHAPE) == 71
    assert len(SEC79_ALL) == len(set(SEC79_ALL)) == 14 and len(SEC79_MODULE_REST) + 1 == REAL_SHAPE[_IL]
    refs = cgr.parse_node_refs(EXCL.entries[0].compensating_control)
    assert refs == [f"{_IL}::test_limit_counts_bytes_read", f"{_EP}::test_row1b_413_streaming",
                    f"{_EP}::test_row1_413_beats_415", f"{_EP}::test_n2_413_beats_401"]
    assert {e.compensating_control for e in EXCL.entries} == {EXCL.entries[0].compensating_control}
    assert list(cgr.S01_COMPENSATING_CASES) == refs  # C2 / SR-36: the pinned map equals the parsed refs
    assert sum(cgr.S01_COMPENSATING_CASES.values()) == len(SEC79_NAMED) == 5
    for ref, n in cgr.S01_COMPENSATING_CASES.items():
        assert len([i for i in SEC79_NAMED if cgr._ref_matches(ref, i)]) == n, ref


def test_pinned_required_modules_exist_and_discovery_adds_the_rest() -> None:
    for m in cgr.S01_REQUIRED_MODULES:  # no stale entry: deleting or renaming one is a reviewed change
        assert (cgr.REPO / m).is_file(), m
    req = cgr.s01_required_modules()
    assert set(cgr.S01_REQUIRED_MODULES) <= set(req)
    assert not [m for m in req if m.startswith(("tests/failure_injection/", "tests/throwaway/")) or "/." in m]


def test_discovery_requires_new_modules_and_skips_ignored_and_hidden_dirs(tmp_path: Path) -> None:
    for rel in ("tests/newarea/test_new.py", "tests/security/sub/test_deep.py", "tests/failure_injection/test_fi.py",
                "tests/throwaway/test_tw.py", "tests/.venv/lib/test_site.py", "tests/ci/__pycache__/test_c.py",
                "tests/ci/helper.py", "tests/newarea/new_test.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("")
    req = cgr.s01_required_modules(tmp_path)
    new = {"tests/newarea/test_new.py", "tests/security/sub/test_deep.py", "tests/newarea/new_test.py"}  # SR-38
    assert set(req) - set(cgr.S01_REQUIRED_MODULES) == new


def test_s01_real_shape_passes_and_prints_the_compensating_tests_as_verified(tmp_path: Path) -> None:
    rc, out = _s01(tmp_path, _good_cases(), _log(f"{P} passed, 3 excluded"))
    assert rc == 0, _fails(out)
    for ref in cgr.parse_node_refs(EXCL.entries[0].compensating_control):
        assert f"compensating test verified PASSED: {ref} (" in out
    assert f"{_EP}::test_row1b_413_streaming (2 testcase(s)" in out
    assert f"floor (SR-30): passed {P} >= S01_MIN_PASSED {cgr.S01_MIN_PASSED}" in out
    assert "compensating control verified: 4 named test(s), 5 testcase(s) PASSED" in out


def test_s01_reviewer_probe_p9_all_14_sec79_tests_removed_counts_fixed_fails(tmp_path: Path) -> None:
    """§11.3 R4 P9: before SR-30 this returned exit 0, `OK: 1234 passed`."""
    cases = _without(_good_cases(), set(SEC79_ALL))
    assert len([c for c in cases if c[1] == "passed"]) == P - 14
    rc, out = _s01(tmp_path, cases, _log(f"{P - 14} passed, 3 excluded"))
    assert rc == 1
    fails = "\n".join(_fails(out))
    for ref in cgr.parse_node_refs(EXCL.entries[0].compensating_control):
        assert f"test {ref} is MISSING from the JUnit" in fails, ref
    assert f"required module {_IL} has no PASSED testcase" in fails and "< S01_MIN_PASSED" in fails


@pytest.mark.parametrize("ref", [f"{_IL}::test_limit_counts_bytes_read", f"{_EP}::test_row1b_413_streaming",
                                 f"{_EP}::test_row1_413_beats_415", f"{_EP}::test_n2_413_beats_401"])
def test_s01_one_compensating_test_missing_fails_naming_it(tmp_path: Path, ref: str) -> None:
    """Count and modules padded back: only the binding can catch it."""
    drop = {c[0] for c in _good_cases() if cgr._ref_matches(ref, c[0])}
    assert drop
    rc, out = _s01(tmp_path, _without(_good_cases(), drop, pad_module=ref.split("::")[0]),
                   _log(f"{P} passed, 3 excluded"))
    assert rc == 1
    assert _fails(out) == [f"check-gate-report: FAIL: compensating control: test {ref} is MISSING from the JUnit "
                           "(it did not run); the exclusion is only valid in a run where its compensating control "
                           "passed"]


@pytest.mark.parametrize("outcome,word", [("skipped", "skipped"), ("failure", "failed"), ("error", "error")])
@pytest.mark.parametrize("nid", [f"{_IL}::test_limit_counts_bytes_read",
                                 f"{_EP}::test_row1b_413_streaming[chunked-lying-content-length-10]"])
def test_s01_compensating_test_not_passed_fails_naming_it(tmp_path: Path, nid: str, outcome: str, word: str) -> None:
    cases = _mut_case(nid, outcome, "BLOCKED: forced")
    rc, out = _s01(tmp_path, cases, _log(f"{P - 1} passed, 3 excluded, 1 {word}"))
    assert rc == 1
    assert f"compensating control: test {nid} is {outcome.upper()}, not PASSED" in out


def test_s01_required_module_dropped_fails(tmp_path: Path) -> None:
    """A module dropped by collect_ignore / --ignore, the count padded back elsewhere."""
    mod = "tests/security/test_injection.py"
    drop = {c[0] for c in _good_cases() if c[0].startswith(mod + "::")}
    rc, out = _s01(tmp_path, _without(_good_cases(), drop, pad_module="tests/contract/test_contracts_s01.py"),
                   _log(f"{P} passed, 3 excluded"))
    assert rc == 1
    assert len(_fails(out)) == 1 and f"required module {mod} has no PASSED testcase" in _fails(out)[0]


def test_s01_below_the_floor_fails_and_at_the_floor_passes(tmp_path: Path) -> None:
    shape = [c for c in _good_cases() if c[0].startswith("tests/contract/test_contracts_s01.py::test_shape_")]
    at_floor = _without(_good_cases(), {c[0] for c in shape[: P - cgr.S01_MIN_PASSED]})
    rc, out = _s01(tmp_path, at_floor, _log(f"{cgr.S01_MIN_PASSED} passed, 3 excluded"))
    assert rc == 0, _fails(out)
    below = _without(_good_cases(), {c[0] for c in shape[: P - cgr.S01_MIN_PASSED + 1]})
    rc, out = _s01(tmp_path, below, _log(f"{cgr.S01_MIN_PASSED - 1} passed, 3 excluded"))
    assert rc == 1
    assert _fails(out) == [f"check-gate-report: FAIL: floor: {cgr.S01_MIN_PASSED - 1} passed < S01_MIN_PASSED "
                           f"{cgr.S01_MIN_PASSED} (tests disappeared since the reviewed run; lower the floor only "
                           "in review)"]


# ---- SR-36: pinned compensating testcases (S01_COMPENSATING_CASES), SR-37 duplicates -------------------

_ROW1B = f"{_EP}::test_row1b_413_streaming"


def test_s01_p10_one_parametrization_of_a_compensating_test_removed_fails(tmp_path: Path) -> None:
    """§12.3 R4 P10: the lying-Content-Length case alone removed, count and module padded back."""
    drop = {f"{_ROW1B}[chunked-lying-content-length-10]"}
    rc, out = _s01(tmp_path, _without(_good_cases(), drop, pad_module=_EP), _log(f"{P} passed, 3 excluded"))
    assert rc == 1
    assert _fails(out) == [f"check-gate-report: FAIL: compensating control: test {_ROW1B} has 1 testcase(s) in the "
                           "JUnit, expected exactly 2 (S01_COMPENSATING_CASES): "
                           "test_row1b_413_streaming[chunked-no-content-length]"]


def test_s01_extra_parametrization_of_a_compensating_test_fails(tmp_path: Path) -> None:
    cases = [*_good_cases(), (f"{_ROW1B}[chunked-extra]", "passed", "")]
    rc, out = _s01(tmp_path, cases, _log(f"{P + 1} passed, 3 excluded"))
    assert rc == 1
    assert len(_fails(out)) == 1 and f"test {_ROW1B} has 3 testcase(s) in the JUnit, expected exactly 2" in _fails(out)[0]


def test_s01_duplicate_testcase_entries_fail(tmp_path: Path) -> None:
    """§12.3 R4 P16 (SR-37): 9 SEC-79 testcases removed and padded with 9 copies of the named one."""
    cases = [*_without(_good_cases(), set(SEC79_MODULE_REST)), *[(SEC79_NAMED[0], "passed", "")] * 9]
    rc, out = _s01(tmp_path, cases, _log(f"{P} passed, 3 excluded"))
    assert rc == 1
    assert f"JUnit: testcase {SEC79_NAMED[0]} appears 10 times, expected once" in "\n".join(_fails(out))


_CC = EXCL.entries[0].compensating_control
_HEAD = "S01-SEC-79: the API's own byte-counted 64 KiB limit"
_FULL = f"{_HEAD} ({_IL}::test_limit_counts_bytes_read, {_ROW1B}, {_EP}::test_row1_413_beats_415, {_EP}::test_n2_413_beats_401)"


def _s01_control(tmp_path: Path, control: str, cases=None, passed: int | None = None) -> tuple[int, list[str]]:
    """Run the check with a copy of the exclusion file whose three compensating_control fields are ``control``."""
    toml = tmp_path / "gate_exclusions.toml"
    text = (HERE.parent / "gate_exclusions.toml").read_text()
    assert text.count(_CC) == 3
    toml.write_text(text.replace(_CC, control))
    sha = rg.parse_exclusions(toml).sha256
    (tmp_path / "j.xml").write_text(_junit(_good_cases() if cases is None else cases))
    (tmp_path / "p.log").write_text(_log(f"{P if passed is None else passed} passed, 3 excluded", sha=sha))
    rc, out = _main(["s01", "--junit", str(tmp_path / "j.xml"), "--log", str(tmp_path / "p.log"),
                     "--exclusions", str(toml)])
    return rc, _fails(out)


def test_s01_equivalent_control_text_passes(tmp_path: Path) -> None:
    """Every reference written in full instead of the ``::name`` shorthand: the same parsed set."""
    rc, fails = _s01_control(tmp_path, _FULL)
    assert rc == 0, fails


def test_s01_p13_partly_unparseable_control_text_with_its_tests_removed_fails(tmp_path: Path) -> None:
    """§12.3 R4 P13: the row1b reference lacks the ``tests/`` prefix (unparseable), and both row1b cases are
    removed (count padded back). The pinned map still requires it."""
    control = f"{_HEAD} ({_IL}::test_limit_counts_bytes_read, test_error_precedence.py::test_row1b_413_streaming)"
    drop = {c[0] for c in _good_cases() if c[0].startswith(_ROW1B + "[")}
    rc, fails = _s01_control(tmp_path, control, _without(_good_cases(), drop, pad_module=_EP))
    assert rc == 1
    for i in IDS:
        assert (f"check-gate-report: FAIL: compensating control of {i}: pinned reference {_ROW1B} is not named by "
                "the compensating_control text (removed, or not parseable as tests/<module>.py::<test>)") in fails
    assert f"check-gate-report: FAIL: compensating control: test {_ROW1B} is MISSING" not in "\n".join(fails)


@pytest.mark.parametrize(
    "control,expect",
    [
        (f"{_FULL[:-1]}, {_IL}::test_body_limit_boundary)", f"reference {_IL}::test_body_limit_boundary is not in "
         "S01_COMPENSATING_CASES"),
        (f"{_HEAD} ({_IL}::test_limit_counts_bytes_read, {_ROW1B}, ::test_row1_413_beats_415)",
         f"pinned reference {_EP}::test_n2_413_beats_401 is not named"),
        (f"{_HEAD} (the whole module {_IL}, {_ROW1B}, ::test_row1_413_beats_415, ::test_n2_413_beats_401)",
         f"reference {_IL} is not in S01_COMPENSATING_CASES"),
        (f"{_HEAD} ({_IL}::test_limit_counts_bytes_read, {_ROW1B}[chunked-no-content-length], "
         "::test_row1_413_beats_415, ::test_n2_413_beats_401)", f"pinned reference {_ROW1B} is not named"),
        (f"{_HEAD} (::test_row1_413_beats_415)", "has no preceding tests/....py module"),
        (f"{_HEAD} and its tests", "names no test node"),
        (f"{_HEAD} ({_IL}::test_does_not_exist)", f"test {_IL}::test_does_not_exist is MISSING"),
        (f"{_FULL[:-1]}, ::test_n5_edge_413_is_error_v1)", "names an EXCLUDED test"),
        (f"{_FULL[:-1]}, {_EP})", "names an EXCLUDED test"),
    ],
    ids=["extra-ref", "ref-removed", "bare-module-instead", "single-param-instead", "dangling-shorthand",
         "no-test-named", "unknown-test", "self-reference", "module-with-the-exclusion"],
)
def test_s01_control_text_not_matching_the_pinned_map_fails(tmp_path: Path, control: str, expect: str) -> None:
    rc, fails = _s01_control(tmp_path, control)
    assert rc == 1 and any(expect in f for f in fails), fails


@pytest.mark.parametrize(
    "text,refs",
    [
        ("tests/a.py, ::b, tests/c/d.py::E::f[1-2] and ::g", ["tests/a.py", "tests/a.py::b", "tests/c/d.py::E::f[1-2]",
                                                               "tests/c/d.py::g"]),
        ("ends a sentence: tests/a.py::t_x.", ["tests/a.py::t_x"]),
        ("(see tests/a.py::k[p-1])", ["tests/a.py::k[p-1]"]),
        ("the module tests/a.py.", ["tests/a.py"]),
        ("tests/a.py::x, ::y, ::x", ["tests/a.py::x", "tests/a.py::y"]),
        ("x/tests/a.py::q, tests/a.py.bak, test_error_precedence.py::test_row1b_413_streaming", None),
        ("::x then tests/a.py::y", None),
    ],
    ids=["shorthand-inherits", "trailing-period", "param", "bare-module", "dedup", "unparseable", "dangling"],
)
def test_parse_node_refs(text: str, refs: list[str] | None) -> None:
    if refs is None:
        with pytest.raises(ValueError):
            cgr.parse_node_refs(text)
    else:
        assert cgr.parse_node_refs(text) == refs


def test_unreadable_junit_is_exit_2(tmp_path: Path) -> None:
    (tmp_path / "j.xml").write_text("<testsuites")
    (tmp_path / "p.log").write_text(_log(f"{P} passed, 3 excluded"))
    assert _main(["s01", "--junit", str(tmp_path / "j.xml"), "--log", str(tmp_path / "p.log")])[0] == 2


def _fi_out(tmp_path: Path, cases, summary: str, part: str = "base") -> tuple[int, list[str]]:
    (tmp_path / "j.xml").write_text(_junit(cases))
    (tmp_path / "p.log").write_text(f"======== {summary} in 22.77s ========\n")
    rc, out = _main(["fi", "--part", part, "--junit", str(tmp_path / "j.xml"), "--log", str(tmp_path / "p.log")])
    return rc, _fails(out)


# The REAL shape of the fi gate run (SR-105): PASSED testcases per module, from the JUnit of the reviewed run
# (S02_SECURITY_REVIEW §21.1: `129 passed`) plus the 24 testcases of S02-T14 (153);
# S03 adds 40 (193), and a second part with 95; S04 adds 4 and 7 to these (197, 102), and a third part with 318. Written out here as well, so a change of the pinned map alone fails.
FI_S03_SHAPE: dict[str, int] = {
    "tests/failure_injection/test_s03_activities.py": 12,
    "tests/failure_injection/test_s03_kill.py": 36,
    "tests/failure_injection/test_s03_monitor.py": 8,
    "tests/failure_injection/test_s03_processes.py": 16,
    "tests/failure_injection/test_s03_relay.py": 30,
}
FI_S04_SHAPE: dict[str, int] = {
    "tests/failure_injection/test_s04_budget.py": 18,
    "tests/failure_injection/test_s04_call.py": 22,
    "tests/failure_injection/test_s04_gateway.py": 28,
    "tests/failure_injection/test_s04_goal.py": 28,
    "tests/failure_injection/test_s04_kill.py": 19,
    "tests/failure_injection/test_s04_money.py": 55,
    "tests/failure_injection/test_s04_monitor.py": 6,
    "tests/failure_injection/test_s04_plan_cost.py": 36,
    "tests/failure_injection/test_s04_processes.py": 15,
    "tests/failure_injection/test_s04_schema.py": 74,
    "tests/failure_injection/test_s04_suspension.py": 17,
}
FI_REAL_SHAPE: dict[str, int] = {
    "tests/failure_injection/test_atomic_rollback.py": 3,
    "tests/failure_injection/test_db_outage.py": 1,
    "tests/failure_injection/test_restart_persistence.py": 1,
    "tests/failure_injection/test_s02_processes.py": 33,
    "tests/failure_injection/test_s02_relay_crash.py": 17,
    "tests/failure_injection/test_s02_relay_delivery.py": 18,
    "tests/failure_injection/test_s02_scratch_cluster.py": 65,
    "tests/failure_injection/test_s03_schema.py": 43,
    "tests/throwaway/test_srq3_indirect_superuser.py": 16,
}
_SC = "tests/failure_injection/test_s02_scratch_cluster.py"
_PORTS = [f"{_SC}::test_scratch_script_refuses_reserved_ports[{p}]"  # 9 real node ids of one parametrized test
          for p in ("55432", "25433", "8000", "8001", "28100", "80", "70000", "", "x")]
FI_GOOD = [(i, "passed", "") for m, n in FI_REAL_SHAPE.items()
           for i in (_PORTS if m == _SC else []) + [f"{m}::test_shape_{k}" for k in range(n - len(_PORTS) * (m == _SC))]]
F = len(FI_GOOD)


def test_fi_real_shape_is_the_reviewed_run_and_every_module_is_pinned() -> None:
    assert cgr.FI_PARTS == {"base": FI_REAL_SHAPE, "s03": FI_S03_SHAPE, "s04": FI_S04_SHAPE}
    assert sum(FI_REAL_SHAPE.values()) == cgr.FI_MIN_PASSED["base"] == F == 197
    assert sum(FI_S03_SHAPE.values()) == cgr.FI_MIN_PASSED["s03"] == 102
    assert sum(FI_S04_SHAPE.values()) == cgr.FI_MIN_PASSED["s04"] == 318
    assert sorted([*FI_REAL_SHAPE, *FI_S03_SHAPE, *FI_S04_SHAPE]) == FI_MODULES  # exactly the modules on disk, each in one part
    assert {m.rsplit("/", 1)[0] for m in FI_REAL_SHAPE} == set(cgr.S01_IGNORED_DIRS)  # what gate-s01 leaves to gate-fi


def test_fi_real_shape_passes(tmp_path: Path) -> None:
    assert _fi_out(tmp_path, FI_GOOD, f"{F} passed") == (0, [])


@pytest.mark.parametrize(
    "drop",
    [f"{_SC}::test_shape_0", _PORTS[3], "tests/failure_injection/test_atomic_rollback.py::test_shape_2"],
    ids=["one-test", "one-parametrization", "one-test-of-a-small-module"],
)
def test_fi_one_testcase_missing_fails(tmp_path: Path, drop: str) -> None:
    mod = drop.split("::")[0]
    n = FI_REAL_SHAPE[mod]
    module_fail = (f"check-gate-report: FAIL: floor: module {mod} has {n - 1} PASSED testcase(s), expected exactly {n} "
                   "(FI_PARTS; change it only in review)")
    rc, fails = _fi_out(tmp_path, _without(FI_GOOD, {drop}), f"{F - 1} passed")
    assert rc == 1 and fails == [module_fail, f"check-gate-report: FAIL: floor: {F - 1} passed < FI_MIN_PASSED {F} (tests "
                                 "disappeared since the reviewed run; lower the floor only in review)"]
    # The total padded back in another module: the counts per module still catch it.
    pad = "tests/throwaway/test_srq3_indirect_superuser.py"
    rc, fails = _fi_out(tmp_path, _without(FI_GOOD, {drop}, pad_module=pad), f"{F} passed")
    assert rc == 1 and len(fails) == 2 and module_fail in fails and f"module {pad} has 17 PASSED" in "".join(fails)


def test_fi_added_testcase_without_raising_the_count_fails(tmp_path: Path) -> None:
    extra = f"{_SC}::test_scratch_script_refuses_reserved_ports[443]"
    rc, fails = _fi_out(tmp_path, [*FI_GOOD, (extra, "passed", "")], f"{F + 1} passed")
    assert rc == 1 and len(fails) == 1 and f"module {_SC} has 66 PASSED testcase(s), expected exactly 65" in fails[0]


@pytest.mark.parametrize("mod", ["tests/failure_injection/test_db_outage.py", "tests/failure_injection/test_s02_processes.py"])
def test_fi_whole_module_missing_fails_even_if_deleted(tmp_path: Path, monkeypatch, mod: str) -> None:
    """The file is gone from disk as well, so discovery does not ask for it; the pinned list still does."""
    repo = tmp_path / "repo"
    for m in FI_REAL_SHAPE | FI_S03_SHAPE | FI_S04_SHAPE:
        if m != mod:
            (repo / m).parent.mkdir(parents=True, exist_ok=True)
            (repo / m).write_text("")
    monkeypatch.setattr(cgr, "REPO", repo)
    n = FI_REAL_SHAPE[mod]
    cases = [c for c in FI_GOOD if not c[0].startswith(mod + "::")]
    rc, fails = _fi_out(tmp_path, cases, f"{F - n} passed")
    assert rc == 1 and len(fails) == 2
    assert f"module {mod} has 0 PASSED testcase(s), expected exactly {n}" in fails[0] and "< FI_MIN_PASSED" in fails[1]


def test_fi_unpinned_module_fails(tmp_path: Path) -> None:
    new = "tests/failure_injection/test_new.py"
    rc, fails = _fi_out(tmp_path, [*FI_GOOD, (f"{new}::test_a", "passed", "")], f"{F + 1} passed")
    assert rc == 1 and len(fails) == 1 and f"module {new} is not in part base of FI_PARTS" in fails[0]


def test_fi_duplicate_testcase_does_not_replace_a_missing_one(tmp_path: Path) -> None:
    cases = [*_without(FI_GOOD, {_PORTS[0]}), (_PORTS[1], "passed", "")]
    rc, fails = _fi_out(tmp_path, cases, f"{F} passed")
    assert rc == 1 and len(fails) == 1 and "appears 2 times, expected once" in fails[0]


@pytest.mark.parametrize(
    "cases,summary,expect",
    [
        ([c for c in FI_GOOD if "test_db_outage" not in c[0]], f"{F - 1} passed",
         "module tests/failure_injection/test_db_outage.py has 0 PASSED testcase(s)"),
        ([*FI_GOOD, ("tests/throwaway/test_srq3_indirect_superuser.py::test_s", "skipped", "x")],
         f"{F} passed, 1 skipped", "::test_s skipped"),
        ([*FI_GOOD, (IDS[0], "skipped", _excluded_msg(EXCL.entries[0]))], f"{F} passed, 1 excluded",
         "skipped: 'EXCLUDED ("),
        ([*FI_GOOD, ("tests/failure_injection/test_db_outage.py::test_f", "failure", "x")],
         f"{F} passed, 1 failed", "::test_f failure"),
        (FI_GOOD, f"{F + 1} passed", f"log: summary is '{F + 1} passed', expected exactly '{F} passed'"),
    ],
    ids=["module-missing", "skip", "excluded", "failure", "mismatch"],
)
def test_fi_bad_run_fails(tmp_path: Path, cases, summary: str, expect: str) -> None:
    rc, fails = _fi_out(tmp_path, cases, summary)
    assert rc == 1 and any(expect in f for f in fails), fails


# ---- the parts of gate-fi: each is complete by itself, and nothing is in none
FI_S03_GOOD = [(f"{m}::test_shape_{i}", "passed", "") for m, n in FI_S03_SHAPE.items() for i in range(n)]
F_S03 = len(FI_S03_GOOD)


def test_fi_a_run_counts_for_its_own_part_only(tmp_path: Path) -> None:
    assert _fi_out(tmp_path, FI_S03_GOOD, f"{F_S03} passed", "s03") == (0, [])
    rc, fails = _fi_out(tmp_path, FI_GOOD, f"{F} passed", "s03")
    assert rc == 1 and sum("has 0 PASSED" in f for f in fails) == 5 and sum("is not in part s03" in f for f in fails) == 9
    rc, fails = _fi_out(tmp_path, FI_S03_GOOD, f"{F_S03} passed")
    assert rc == 1 and sum("has 0 PASSED" in f for f in fails) == 9 and f"{F_S03} passed < FI_MIN_PASSED {F}" in fails[-1]


@pytest.mark.parametrize("part", ["base", "s03"])
def test_fi_a_module_in_no_part_fails_both(tmp_path: Path, monkeypatch, part: str) -> None:
    new = "tests/failure_injection/test_new.py"
    monkeypatch.setattr(cgr, "fi_modules_on_disk", lambda: [*FI_MODULES, new])
    good = FI_GOOD if part == "base" else FI_S03_GOOD
    assert _fi_out(tmp_path, good, f"{len(good)} passed", part) == (
        1, [f"check-gate-report: FAIL: module {new} is in no part of FI_PARTS, so no gate runs it"])


def test_fi_a_module_in_both_parts_fails(tmp_path: Path, monkeypatch) -> None:
    twice = "tests/failure_injection/test_db_outage.py"
    monkeypatch.setitem(cgr.FI_PARTS, "s03", cgr.FI_PARTS["s03"] | {twice: cgr.FI_PARTS["base"][twice]})
    assert _fi_out(tmp_path, FI_GOOD, f"{F} passed") == (
        1, [f"check-gate-report: FAIL: module {twice} is in more than one part of FI_PARTS, so its testcases would count 2 times"])


def test_fi_each_part_has_one_hosted_job_and_one_target() -> None:
    """A part that no job runs would be missing without a word."""
    jobs = re.split(r"(?m)^  (?=[a-z0-9-]+:$)", (REPO / ".github/workflows/ci.yml").read_text().split("\njobs:\n")[1])[1:]
    runs = [(job.split(":")[0], run) for job in jobs for run in re.findall(r"(?m)^        run: (make gate-fi\S*)$", job)]
    assert runs == [("gate-fi", "make gate-fi-base"), ("gate-fi-s03", "make gate-fi-s03"), ("gate-fi-s04", "make gate-fi-s04")]
    makefile = (REPO / "Makefile").read_text()
    assert set(re.findall(r"(?m)^\tinfra/local/gate-fi\.sh (\S+)$", makefile)) == {"all", *cgr.FI_PARTS}


def test_fi_modules_are_what_pytest_gets() -> None:
    assert _main(["fi-modules", "--part", "s03"]) == (0, "\n".join(FI_S03_SHAPE) + "\n")
    script = (REPO / "infra/local/gate-fi.sh").read_text()
    assert 'fi-modules --part "$PART"' in script and 'fi --part "$PART"' in script


def test_fi_a_part_without_a_module_is_never_clean(tmp_path: Path, monkeypatch) -> None:
    """Also with a run that is green in every other way, and with no run at all."""
    monkeypatch.setitem(cgr.FI_PARTS, "s04", {})
    monkeypatch.setitem(cgr.FI_MIN_PASSED, "s04", 0)  # the count does not help either
    rc, fails = _fi_out(tmp_path, [], "0 passed", "s04")
    assert rc == 1 and fails == ["check-gate-report: FAIL: floor: part s04 of FI_PARTS names no module, so nothing was tested"]
    rc, out = _main(["fi-modules", "--part", "s04"])
    assert rc == 1 and "part s04 of FI_PARTS names no module" in out


def test_fi_script_starts_nothing_for_a_part_without_a_module(tmp_path: Path) -> None:
    run = _gate_fi(tmp_path, "s04", NO_MODULE="1")
    assert run.returncode == 1 and run.stdout.endswith("RESULT: FAIL (no module to run)\n") and not (tmp_path / "calls").exists(), run.stdout + run.stderr


def _gate_fi(folder: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """The real script in a folder of its own, with stand-ins for the stack (it notes its calls), pytest and python."""
    stack = """#!/usr/bin/env bash
echo "$REVENUEOS_FI_PROJECT ${REVENUEOS_FI_PG_PORT:-default} $1" >>calls
[[ "$1 $REVENUEOS_FI_PROJECT" != "up ${BROKEN:-}" ]]
"""
    for name, body in {"tests/fixtures/fi_stack.sh": stack, "tests/.venv/bin/pytest": "", "tests/.venv/bin/python": "#!/bin/sh\n[ -n \"$NO_MODULE\" ] || echo m\n"}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body)
        (folder / name).chmod(0o755)
    (folder / "infra/local").mkdir(parents=True)
    for name in ("gate-fi.sh", "test-ports.sh"):
        shutil.copy(REPO / "infra/local" / name, folder / "infra/local")
    return subprocess.run([str(folder / "infra/local/gate-fi.sh"), *args], env={"PATH": os.environ["PATH"], **env},
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("broken", ["", "revenueos-fi", "revenueos-fi-s03", "revenueos-fi-s04"], ids=["all-pass", "base-fails", "s03-fails", "s04-fails"])
def test_fi_all_passes_only_if_every_part_passes(tmp_path: Path, broken: str) -> None:
    run = _gate_fi(tmp_path, BROKEN=broken)
    assert run.returncode == (1 if broken else 0) and run.stdout.endswith(
        "RESULT: FAIL (see build/gate-fi/)\n" if broken else "RESULT: PASS (all parts)\n"), run.stdout + run.stderr
    ups = {line for line in (tmp_path / "calls").read_text().splitlines() if line.endswith(" up")}
    assert ups == {"revenueos-fi default up", "revenueos-fi-s03 25442 up", "revenueos-fi-s04 25443 up"}, "the parts must not share a stack"
    assert {p.name for p in (tmp_path / "build/gate-fi").iterdir()} == {"base", "s03", "s04"}


@pytest.mark.parametrize("args,env", [(["all"], {"CI": "true"}), (["s02"], {})], ids=["all-in-ci", "unknown-part"])
def test_fi_script_refuses(tmp_path: Path, args: list[str], env: dict[str, str]) -> None:
    assert _gate_fi(tmp_path, *args, **env).returncode == 2 and not (tmp_path / "calls").exists()


# ---- tests written before their product code (T9 of the S03 design)
@pytest.mark.parametrize(
    "pending,record,want",
    [
        ("pending_s03_kill.py", "S02_GATE.md", []),
        ("pending_s03_kill.py", "S03_GATE.md", ["was never run, and docs/evidence has the gate record of stage 3"]),
        ("pending_s03_kill.py", "s04-gate.md", ["was never run, and docs/evidence has the gate record of stage 4"]),
        ("pending_kill.py", "S02_GATE.md", ["the name must be pending_sNN_*.py"]),
        ("test_s03_kill.py", "S03_GATE.md", []),
    ],
    ids=["stage-open", "stage-recorded", "later-stage-recorded", "no-stage-in-the-name", "none-left"],
)
def test_no_pending_test_is_left_when_the_stage_is_recorded(tmp_path: Path, pending: str, record: str, want: list[str]) -> None:
    for name in (f"tests/failure_injection/{pending}", f"docs/evidence/{record}", "docs/evidence/gate-s03.log"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).touch()
    got = cgr.pending_problems(tmp_path)
    assert len(got) == len(want) and all(w in g for w, g in zip(want, got, strict=True)), got


def test_the_pending_files_of_this_repository_are_in_order() -> None:
    assert _real_pending_problems(cgr.REPO) == []


def test_a_pending_test_fails_both_gates(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(cgr, "pending_problems", lambda repo: ["left behind"])
    rc, out = _s01(tmp_path, _good_cases(), _log(f"{P} passed, 3 excluded"))
    assert rc == 1 and _fails(out) == ["check-gate-report: FAIL: pending tests: left behind"]
    assert _fi_out(tmp_path, FI_GOOD, f"{F} passed") == (1, ["check-gate-report: FAIL: pending tests: left behind"])
