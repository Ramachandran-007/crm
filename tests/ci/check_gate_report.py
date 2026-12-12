#!/usr/bin/env python3
"""Result check for the gate runs (``make gate-s01`` / ``make gate-fi``; S01-ratified §8.5, §8.6).

Reads the pytest JUnit XML and the pytest log of ONE gate run and fails unless the run is a clean gate
result. Used by ``infra/local/gate-s01.sh`` and ``infra/local/gate-fi.sh``, so the developer and CI apply
the same rule.

What pytest emits for a Q-98 (SRQ-1) named exclusion (checked on pytest 9.2, xunit2): the root conftest
reports it with outcome ``skipped`` (never ``passed``), category ``excluded`` in the terminal summary
(``N passed, 3 excluded``), and in the JUnit a ``<skipped type="pytest.skip" message="EXCLUDED (S01-SEC-80,
<ruling>): BLOCKED: <reason>">``. JUnit has no "excluded" outcome, so a reader could take it for an
ordinary skip. In gate mode an ordinary skip is a FAILURE (SR-06), so this check makes the artifact
unambiguous by enforcing: **every** ``<skipped>`` in a gate JUnit is one of the ids in
``tests/gate_exclusions.toml``, carries the ``EXCLUDED (`` message with that entry's row and exact
BLOCKED reason, and the set of such ids equals the file's ids exactly.

``s01`` mode (``make gate-s01``):
  * JUnit: 0 failures, 0 errors; ``skipped`` == number of exclusion entries; each exclusion id appears
    exactly once, as a ``<skipped>`` with message ``EXCLUDED (<row id>, ...): BLOCKED: <blocked_reason>``,
    and with no ``<failure>``/``<error>``; no other testcase is skipped, failed or errored; > 0 passed.
  * Log: the final summary line is exactly ``<passed> passed, <n> excluded in ...`` (no failed, skipped,
    error, xfailed, xpassed or deselected part; a ``N warnings`` part is ignored), with the same numbers as
    the JUnit;
    the "gate exclusions" section reports ``EXCLUDED: <n>`` and lists exactly the file's ids.
  * Writes ``--report`` (human-readable list: id, row, ruling, compensating control, expiry, JUnit
    message) and prints it, so the EXCLUDED list is in the CI log and in the artifacts.
``fi`` mode (``make gate-fi``): 0 failures, errors and skipped, nothing EXCLUDED; the summary line is
  exactly ``<passed> passed in ...``; every test module under each ``--require-module`` directory has at
  least one passing testcase (non-vacuity: FI 5/5 and Q-100 (SRQ-3) really ran).

Exit codes: 0 clean; 1 the run is not a clean gate result (every reason is printed); 2 unreadable input.

Usage:
  check_gate_report.py s01 --junit X.xml --log X.log [--exclusions tests/gate_exclusions.toml] [--report OUT]
  check_gate_report.py fi --junit X.xml --log X.log --require-module tests/failure_injection ...
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))
from revenueos_gate import ExclusionError, ExclusionSet, parse_exclusions  # noqa: E402

SUMMARY_RE = re.compile(r"^=*\s*(?P<body>\d+ [a-z]+(?:, \d+ [a-z]+)*) in [\d.]+s\b")
EXCLUDED_COUNT_RE = re.compile(r"^EXCLUDED: (\d+)$")
EXCLUDED_ID_RE = re.compile(r"^EXCLUDED (tests/\S+)$")


@dataclass
class Case:
    nodeid: str
    outcome: str  # passed | skipped | failure | error | multiple
    message: str = ""


@dataclass
class Result:
    problems: list[str] = field(default_factory=list)
    passed: int = 0
    excluded: list[tuple[str, str]] = field(default_factory=list)  # (id, junit message)

    def fail(self, msg: str) -> None:
        self.problems.append(msg)


def _nodeid(classname: str, name: str) -> str:
    """pytest xunit2: classname = dotted module path (+ ``.Class``), name = function[param]."""
    parts = classname.split(".")
    # A class segment starts with an upper-case letter by pytest convention (Test*); the suite uses none,
    # but keep it correct: module path = the leading lower-case segments.
    mod = [p for p in parts if not p[:1].isupper()]
    cls = [p for p in parts if p[:1].isupper()]
    return "/".join(mod) + ".py::" + "::".join([*cls, name])


def read_junit(path: Path) -> tuple[dict[str, int], list[Case]]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    cases: list[Case] = []
    for s in suites:
        for k in totals:
            totals[k] += int(s.get(k, "0"))
        for tc in s.iter("testcase"):
            nid = _nodeid(tc.get("classname", ""), tc.get("name", ""))
            kids = [c for c in tc if c.tag in ("failure", "error", "skipped")]
            if not kids:
                cases.append(Case(nid, "passed"))
            elif len(kids) > 1:
                cases.append(Case(nid, "multiple", "; ".join(f"{c.tag}: {c.get('message', '')}" for c in kids)))
            else:
                k = kids[0]
                cases.append(Case(nid, "failure" if k.tag == "failure" else k.tag, k.get("message", "")))
    return totals, cases


def final_summary(log_text: str) -> str | None:
    """The last pytest summary body, with a trailing ``N warning(s)`` part removed (warnings are reported
    by pytest but are not an outcome; every outcome word stays and is compared exactly)."""
    found = [m.group("body") for ln in log_text.splitlines() if (m := SUMMARY_RE.match(ln.strip()))]
    if not found:
        return None
    return ", ".join(p for p in found[-1].split(", ") if not re.fullmatch(r"\d+ warnings?", p))


def check_s01(junit: Path, log: Path, excl: ExclusionSet) -> Result:
    res = Result()
    totals, cases = read_junit(junit)
    wanted = excl.by_id()
    by_id: dict[str, list[Case]] = {}
    for c in cases:
        by_id.setdefault(c.nodeid, []).append(c)
    if totals["failures"] or totals["errors"]:
        res.fail(f"JUnit: failures={totals['failures']} errors={totals['errors']} (must be 0)")
    if totals["skipped"] != len(wanted):
        res.fail(f"JUnit: skipped={totals['skipped']}, expected exactly {len(wanted)} (the EXCLUDED ids)")
    for eid, entry in wanted.items():
        got = by_id.get(eid, [])
        if len(got) != 1:
            res.fail(f"JUnit: exclusion id {eid} appears {len(got)} time(s), expected exactly once")
            continue
        c = got[0]
        if c.outcome == "passed":
            res.fail(f"JUnit: exclusion id {eid} is recorded as PASSED; a named exclusion is never passed")
            continue
        if c.outcome != "skipped":
            res.fail(f"JUnit: exclusion id {eid} is recorded as {c.outcome} ({c.message[:200]!r}), not EXCLUDED")
            continue
        row_id = entry.row.split()[0]
        if not c.message.startswith(f"EXCLUDED ({row_id}, ") or not c.message.endswith(f"BLOCKED: {entry.blocked_reason}"):
            res.fail(f"JUnit: exclusion id {eid} is skipped with message {c.message[:200]!r}; expected "
                     f"'EXCLUDED ({row_id}, ...): BLOCKED: {entry.blocked_reason}'")
            continue
        res.excluded.append((eid, c.message))
    for c in cases:
        if c.nodeid in wanted:
            continue
        if c.outcome == "passed":
            res.passed += 1
        elif c.outcome == "skipped":
            res.fail(f"JUnit: {c.nodeid} is skipped ({c.message[:200]!r}) but is not a named exclusion "
                     "(a gate-mode skip is a failure, SR-06)")
        else:
            res.fail(f"JUnit: {c.nodeid} {c.outcome}: {c.message[:200]!r}")
    if res.passed == 0:
        res.fail("JUnit: 0 passed testcases (a gate run must not pass vacuously)")

    text = log.read_text(errors="replace")
    body = final_summary(text)
    expect = f"{res.passed} passed, {len(wanted)} excluded"
    if body is None:
        res.fail("log: no pytest summary line found")
    elif body != expect:
        res.fail(f"log: summary is {body!r}, expected exactly {expect!r} (0 failed, 0 errors, 0 skipped)")
    counts = [int(m.group(1)) for ln in text.splitlines() if (m := EXCLUDED_COUNT_RE.match(ln.strip()))]
    listed = [m.group(1) for ln in text.splitlines() if (m := EXCLUDED_ID_RE.match(ln.strip()))]
    if counts != [len(wanted)]:
        res.fail(f"log: 'EXCLUDED: N' line(s) {counts}, expected exactly [{len(wanted)}]")
    if sorted(listed) != sorted(wanted):
        res.fail(f"log: EXCLUDED section lists {sorted(listed)}, expected exactly {sorted(wanted)}")
    if f"sha256={excl.sha256}" not in text:
        res.fail(f"log: the gate-exclusions section does not name the exclusion file's sha256 {excl.sha256}")
    return res


def check_fi(junit: Path, log: Path, required: list[str]) -> Result:
    res = Result()
    totals, cases = read_junit(junit)
    if totals["failures"] or totals["errors"] or totals["skipped"]:
        res.fail(f"JUnit: failures={totals['failures']} errors={totals['errors']} skipped={totals['skipped']} (all must be 0)")
    for c in cases:
        if c.outcome == "passed":
            res.passed += 1
        else:
            res.fail(f"JUnit: {c.nodeid} {c.outcome}: {c.message[:200]!r}")
    passed_modules = {c.nodeid.split("::", 1)[0] for c in cases if c.outcome == "passed"}
    for d in required:
        mods = sorted(p.relative_to(REPO).as_posix() for p in (REPO / d).rglob("test_*.py"))
        if not mods:
            res.fail(f"--require-module {d}: no test modules found (the check would be vacuous)")
        for m in mods:
            if m not in passed_modules:
                res.fail(f"JUnit: no passing testcase from {m} (required module did not run)")
    body = final_summary(log.read_text(errors="replace"))
    expect = f"{res.passed} passed"
    if body is None:
        res.fail("log: no pytest summary line found")
    elif body != expect:
        res.fail(f"log: summary is {body!r}, expected exactly {expect!r}")
    return res


def report_text(res: Result, excl: ExclusionSet) -> str:
    entries = excl.by_id()
    lines = [
        "gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5): EXCLUDED, never passed",
        f"file: {excl.path} sha256={excl.sha256}",
        f"passed: {res.passed}   EXCLUDED: {len(res.excluded)}   failed: 0   errors: 0   skipped (non-excluded): 0",
    ]
    for eid, msg in res.excluded:
        e = entries[eid]
        lines += [
            f"EXCLUDED {eid}",
            f"    row: {e.row}",
            f"    ruling: {e.ruling}",
            f"    compensating control: {e.compensating_control}",
            f"    expires: {e.expires}",
            f"    junit: <skipped message={msg!r}>",
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("mode", choices=("s01", "fi"))
    ap.add_argument("--junit", required=True, type=Path)
    ap.add_argument("--log", required=True, type=Path)
    ap.add_argument("--exclusions", type=Path, default=REPO / "tests" / "gate_exclusions.toml")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--require-module", action="append", default=[])
    args = ap.parse_args(argv)
    try:
        if args.mode == "s01":
            excl = parse_exclusions(args.exclusions)
            res = check_s01(args.junit, args.log, excl)
        else:
            if not args.require_module:
                ap.error("fi mode needs at least one --require-module")
            excl = None
            res = check_fi(args.junit, args.log, args.require_module)
    except (OSError, ET.ParseError, ExclusionError, ValueError) as exc:
        print(f"check-gate-report: unreadable input: {exc}", file=sys.stderr)
        return 2
    if res.problems:
        for p in res.problems:
            print(f"check-gate-report: FAIL: {p}", file=sys.stderr)
        print(f"check-gate-report [{args.mode}]: NOT a clean gate result ({len(res.problems)} problem(s))", file=sys.stderr)
        return 1
    if excl is not None:
        text = report_text(res, excl)
        print(text, end="")
        if args.report:
            args.report.write_text(text)
        print(f"check-gate-report [s01]: OK: {res.passed} passed, {len(res.excluded)} EXCLUDED (exactly the "
              f"{len(res.excluded)} ids of {args.exclusions}), 0 failed, 0 errors, 0 skipped")
    else:
        print(f"check-gate-report [fi]: OK: {res.passed} passed, 0 failed, 0 errors, 0 skipped, 0 excluded; "
              f"every module under {', '.join(args.require_module)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
