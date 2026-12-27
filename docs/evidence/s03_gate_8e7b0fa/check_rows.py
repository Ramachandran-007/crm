#!/usr/bin/env python3
"""Checks the S03 ROWS.md against the JUnit files of gate-s01 and of both parts of gate-fi.

  python3 check_rows.py [--repo DIR] [--rows FILE] [--s01 JUNIT] [--base JUNIT] [--s03 JUNIT]

One file may hold both parts of gate-fi: name it twice. A testcase ID of the appendix must be in the file of its run, exactly
once, and passed. A `path::function` xN of the tables must have exactly N cases there. An S03 test in a file that no row names is
said too. Exit 0: all good. 1: a problem. 2: unusable input.
"""
import argparse
import collections
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RUNS = {"gate-s01": "s01", "gate-fi-base": "base", "gate-fi-s03": "s03"}
DEFAULT = {"s01": "build/gate-s01/s01-gate-junit.xml", "base": "build/gate-fi/base/fi-junit.xml", "s03": "build/gate-fi/s03/fi-junit.xml"}


def read(path):
    root = ET.parse(path).getroot()  # noqa: S314 - our own pytest output, not untrusted data
    out = collections.defaultdict(list)
    for tc in root.iter("testcase"):
        bad = [c.tag for c in tc if c.tag in ("failure", "error", "skipped")]
        out[(tc.get("classname") or "").replace(".", "/") + ".py::" + tc.get("name", "")].append(bad[0] if bad else "passed")
    return out, [s.get("timestamp") for s in root.iter("testsuite")]


def main():
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser()
    p.add_argument("--repo", default=".")
    p.add_argument("--rows", default=str(here / "ROWS.md"))
    for k in DEFAULT:
        p.add_argument(f"--{k}")
    a = p.parse_args()
    runs = {}
    for run, key in RUNS.items():
        path = getattr(a, key) or f"{a.repo}/{DEFAULT[key]}"
        try:
            runs[run], started = read(path)
        except (OSError, ET.ParseError) as e:
            print(f"UNUSABLE {run}: {e}")
            return 2
        count = collections.Counter(s for v in runs[run].values() for s in v)
        print(f"{run}: {path}\n  started {started}, {dict(count)}")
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
    funcs, mark = set(), r"\*\*(gate-s01|gate-fi-base|gate-fi-s03):\*\*"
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
    s03 = re.compile(r"tests/(failure_injection|security|security/unit)/test_s03_\w+\.py::|tests/ci/test_s03_replay\.py::")
    extra = {k for r in runs.values() for k in r if s03.match(k)} - ids
    problems += [f"no row names {k}" for k in sorted(extra)]
    rows = set(re.findall(r"^\| (\d\d) \|", tables, re.M))
    missing = {f"{i:02d}" for i in range(1, 69)} - rows
    if not listed or not funcs or missing:
        print(f"UNUSABLE rows file: {len(listed)} IDs, {len(funcs)} functions, rows missing: {sorted(missing)}")
        return 2
    for x in problems:
        print("PROBLEM", x)
    print(f"{len(ids)} testcase IDs and {len(funcs)} table entries checked, {len(problems)} problem(s)")
    return 1 if problems else 0


sys.exit(main())
