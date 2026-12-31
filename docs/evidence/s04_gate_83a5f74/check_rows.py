#!/usr/bin/env python3
"""Checks the S04 ROWS.md against the JUnit files of gate-s01 and of the three parts of gate-fi.

  python3 check_rows.py [--repo DIR] [--rows FILE] [--s01 JUNIT] [--base JUNIT] [--s03 JUNIT] [--s04 JUNIT]
  python3 check_rows.py --collected FILE [--rows FILE]    only the names and counts, before any run: NOT A RESULT

Each of the four files may also be the log of that job on GitHub, *.log, as it lies in s04_gate_hosted_*/ (the S01 gate is gate-g1-g3.log, the
base part gate-g4-failure-injection.log). Its lines "PASSED <ID>", "FAILED <ID> - ..." and "ERROR <ID> - ..." (pytest -rA) are read then.
FILE of --collected holds one test ID per line, from `pytest --collect-only -q`, or JSON lists that begin with the ID.
A testcase ID of the appendix must be in the file of its run, exactly once, and passed. A `path::function` xN of the tables must have
exactly N cases there. An S04 test of tests/failure_injection or tests/security/unit that no row names is said too. Exit 0: all good. 1: a problem. 2: unusable input.
"""
import argparse
import collections
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RUNS = {"gate-s01": "s01", "gate-fi-base": "base", "gate-fi-s03": "s03", "gate-fi-s04": "s04"}
DEFAULT = {"s01": "build/gate-s01/s01-gate-junit.xml", "base": "build/gate-fi/base/fi-junit.xml", "s03": "build/gate-fi/s03/fi-junit.xml",
           "s04": "build/gate-fi/s04/fi-junit.xml"}


def read_log(path):
    """The short test summary of a job log. Every line of GitHub begins with a time."""
    out = collections.defaultdict(list)
    lines = [re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ", "", x) for x in Path(path).read_text(encoding="utf-8").splitlines()]
    for line in lines:
        if m := re.match(r"(PASSED|FAILED|ERROR) (tests/\S+\.py::.*)", line):
            out[m[2] if m[1] == "PASSED" else m[2].split(" - ")[0]].append(m[1].lower())
    total = [x.strip("= ") for x in lines if re.match(r"=+ .*\d+ passed.* in [\d.]+s", x)]
    if len(total) != 1 or int(re.search(r"(\d+) passed", total[0])[1]) != sum(v == ["passed"] for v in out.values()):
        raise OSError(f"{path}: the IDs of the log do not add up to its summary {total}")
    return out, total


def read(path):
    if str(path).endswith(".log"):
        return read_log(path)
    root = ET.parse(path).getroot()  # noqa: S314 - our own pytest output, not untrusted data
    out = collections.defaultdict(list)
    for tc in root.iter("testcase"):
        bad = [c.tag for c in tc if c.tag in ("failure", "error", "skipped")]
        out[(tc.get("classname") or "").replace(".", "/") + ".py::" + tc.get("name", "")].append(bad[0] if bad else "passed")
    return out, [s.get("timestamp") for s in root.iter("testsuite")]


def run_of(name):
    """Which gate run collects this file. For --collected only; the JUnit files say it by themselves."""
    if not name.startswith(("tests/failure_injection/", "tests/throwaway/")):
        return "gate-s01"
    if re.search(r"/test_s04_\w+\.py::", name):
        return "gate-fi-s04"
    return "gate-fi-s03" if re.search(r"/test_s03_(kill|activities|monitor|processes|relay)\.py::", name) else "gate-fi-base"


def main():
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser()
    p.add_argument("--repo", default=".")
    p.add_argument("--rows", default=str(here / "ROWS.md"))
    p.add_argument("--collected")
    for k in DEFAULT:
        p.add_argument(f"--{k}")
    a = p.parse_args()
    runs = {}
    if a.collected:
        names = [json.loads(x)[0] if x.startswith("[") else x for x in Path(a.collected).read_text(encoding="utf-8").splitlines() if "::" in x]
        if len(names) != len(set(names)):
            print("UNUSABLE collection: an ID is there twice")
            return 2
        runs = {run: collections.defaultdict(list) for run in RUNS}
        for name in names:
            runs[run_of(name)][name].append("passed")  # only "it exists", see the last line
        print(f"collected: {len(names)} IDs")
    for run, key in () if a.collected else RUNS.items():
        path = getattr(a, key) or f"{a.repo}/{DEFAULT[key]}"
        try:
            runs[run], started = read(path)
        except (OSError, ET.ParseError) as e:
            print(f"UNUSABLE {run}: {e}")
            return 2
        count = collections.Counter(s for v in runs[run].values() for s in v)
        print(f"{run}: {path}\n  {started}, {dict(count)}")
        if not count["passed"]:
            print(f"UNUSABLE {run}: no passed testcase")
            return 2
    text = Path(a.rows).read_text(encoding="utf-8")
    m = re.search(r"^```jsonl\n(.*?)^```", text, re.S | re.M)
    listed = [json.loads(line) for line in m.group(1).splitlines()] if m else []
    tables = text[: m.start()] if m else text
    problems = []
    for run, tid in sorted({(r, t) for _, r, t in listed}):
        got = runs[run].get(tid, [])
        if got != ["passed"]:
            where = ", ".join(sorted({w for w, r, t in listed if (r, t) == (run, tid)}))
            problems.append(f"[{run}] {tid} (rows {where}): {', '.join(got) or 'NOT IN THE RUN'}")
    funcs, mark = set(), r"\*\*(gate-s01|gate-fi-base|gate-fi-s03|gate-fi-s04):\*\*"
    for line in tables.splitlines():
        parts = re.split(mark, line)
        for run, part in zip(parts[1::2], parts[2::2], strict=True):
            funcs |= {(run, f, int(n)) for f, n in re.findall(r"`(tests/[^`]+)` ×(\d+)", part)}
    for run, f, n in sorted(funcs):
        cases = [k for k in runs[run] if k == f or k.startswith(f + "[")]
        if len(cases) != n:
            problems.append(f"[{run}] table: {f} has {len(cases)} cases, the table says {n}")
    ids = {t for _, _, t in listed}
    problems += [f"table: {f} is not in the appendix" for _, f, _ in sorted(funcs) if not any(i == f or i.startswith(f + "[") for i in ids)]
    s04 = re.compile(r"tests/(failure_injection|security/unit)/test_s04_\w+\.py::")
    extra = {k for r in runs.values() for k in r if s04.match(k)} - ids
    problems += [f"no row names {k}" for k in sorted(extra)]
    first = tables.split("## 2. ")[0]
    rows = set(re.findall(r"^\| (\d\d|SPEND-\d\d) \|", first, re.M))
    missing = ({f"{i:02d}" for i in range(1, 20)} | {f"SPEND-{i:02d}" for i in range(1, 8)}) - rows
    if not listed or not funcs or missing:
        print(f"UNUSABLE rows file: {len(listed)} IDs, {len(funcs)} functions, rows missing: {sorted(missing)}")
        return 2
    for x in problems:
        print("PROBLEM", x)
    print(f"{len(ids)} testcase IDs and {len(funcs)} table entries checked, {len(problems)} problem(s)"
          + (" - names only, NOT A RESULT" if a.collected else ""))
    return 1 if problems else 0


sys.exit(main())
