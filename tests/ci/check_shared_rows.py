#!/usr/bin/env python3
"""One place locks the rows that many effects hold shared, and takes advisory locks (SR-153; S04 design section 24.1).

An effect holds the tenant by its gate and then its row; whoever changes the row takes the gate alone. One path that locks the
row without the gate is enough to make a suspension wait long again. So only
``packages/persistence/src/revenueos_persistence/advisory_locks.py`` may do either. Scanned: the SQL text in ``*.py`` and
``*.sql`` under ``apps/`` and ``packages/``, the migrations too, but not each member's own tests; and ``infra/local/``, there
also ``*.sh``, whose lines that start with # are left out. A command there calls a function of the module, it holds no SQL for it.

A finding is, outside that module:
  * a name that starts with ``pg_advisory`` or ``pg_try_advisory``, in SQL or as an attribute (``func.pg_advisory_lock``);
  * a row lock (``FOR SHARE``, ``FOR UPDATE`` and their ``KEY`` forms) in a statement that reads one of ``ROWS``, or a table
    whose name is filled in later. With ``OF x`` it counts only if ``x`` is such a table, by name or alias;
  * ``LOCK TABLE`` or ``LOCK`` of such a table;
  * SQLAlchemy's ``with_for_update``, which names no table that this check can read.
Two exceptions, by name, because they set and compare the right to take such a lock and take none:
  * the function ``lock_rights`` in ``infra/local/s04-operator.sh``: names after GRANT or REVOKE EXECUTE ON FUNCTION,
    and a quoted name with its argument types, to read the rights back;
  * ``role_catalog.py`` in the same package: a string that is one name with its argument types and nothing else.
Reading ``pg_locks`` is no finding anywhere.
Inside the module: a class number that two ``SharedRow`` have, or that is not written as a number.
The module itself must exist and hold a ``SharedRow`` for each of ``ROWS``, so that the check cannot look in the wrong place.
Not detected: SQL whose lock is put together at run time. An ``UPDATE`` of these tables is the business of
``check_one_writer.py``.

Exit codes: 0 clean; 1 findings (file:line); 2 nothing to scan, or a file that cannot be parsed.
Usage: check_shared_rows.py [--root DIR]
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_one_writer import HIDDEN, HOLE, PERSISTENCE, REPO, SKIP, texts  # noqa: E402

MODULE = f"{PERSISTENCE}/advisory_locks.py"
CATALOG = f"{PERSISTENCE}/role_catalog.py"
RIGHTS_STEP = "infra/local/s04-operator.sh"
ROWS = {"tenants"}  # S07 adds the platform's row, S09 the users

ADVISORY = re.compile(r"\bpg_(?:try_)?advisory\w*", re.I)
SIGNATURE = re.compile(r"pg_(?:try_)?advisory\w*\([a-z,]*\)")
RIGHTS = re.compile(r"\b(?:GRANT|REVOKE)\s+EXECUTE\s+ON\s+FUNCTION\b[\w\s.,()]*$", re.I)
NAME = r"(?:\"?\w+\"?\s*\.\s*)?\"?(?P<table>\w+|[" + HOLE + r"{%])\"?"
# "FOR UPDATE TO role" is a policy, not a lock.
LOCK = re.compile(
    r"\bFOR\s+(?:NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)\b(?!\s+TO\b)"
    r"(?:\s+OF\s+(?P<of>\"?\w+\"?(?:\s*[.,]\s*\"?\w+\"?)*))?",
    re.I,
)
WHOLE = re.compile(r"\bLOCK\s+(?:TABLE\s+)?(?:ONLY\s+)?" + NAME, re.I)
SOURCE = re.compile(r"(?:\b(?:FROM|JOIN)\b|,)\s*(?:ONLY\s+)?" + NAME + r"(?:\s+(?:AS\s+)?\"?(?P<alias>\w+))?", re.I)


def blanked(sql: str) -> str:
    return re.sub(r"--[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), sql, flags=re.S)


def row_locks(sql: str) -> Iterator[tuple[int, str]]:
    """(position, table) of every lock on one of ROWS, or on a table that cannot be read, statement by statement."""
    start = 0
    for statement in sql.split(";"):
        read = [(m["table"].lower(), (m["alias"] or "").lower()) for m in SOURCE.finditer(statement)]
        for m in LOCK.finditer(statement):
            of = {n.split(".")[-1].strip(' "\n\t').lower() for n in (m["of"] or "").split(",")} - {""}
            for table, alias in read:
                if (table in ROWS or table in HIDDEN) and (not of or table in of or alias in of):
                    yield start + m.start(), "a table whose name is filled in later" if table in HIDDEN else table
                    break
        start += len(statement) + 1
    for m in WHOLE.finditer(sql):
        if m["table"].lower() in ROWS:
            yield m.start(), m["table"].lower()


def allowed(shown: str, text: str, at: int) -> bool:
    """One of the two exceptions: is the name at this place only named, to set or to compare the right?"""
    if shown == CATALOG:
        return SIGNATURE.fullmatch(text) is not None
    if shown == RIGHTS_STEP:
        start = text.find("\nlock_rights() {\n")
        quoted = text[at - 1] == "'" and re.match(SIGNATURE.pattern + "'", text[at:]) is not None
        return 0 <= start < at < text.find("\n}\n", start) and (quoted or RIGHTS.search(text, start, at) is not None)
    return False


def scan(shown: str, raw: str) -> Iterator[str]:
    tree = ast.parse(raw, shown) if shown.endswith(".py") else None
    shell = shown.endswith(".sh")  # there "--" begins an option and not a comment
    for line, text in texts(tree) if tree else [(1, raw)]:
        sql = re.sub(r"(?m)^[ \t]*#.*$", "", text) if shell else blanked(text)
        for m in ADVISORY.finditer(sql):
            if allowed(shown, sql, m.start()):
                continue
            yield f"{shown}:{line + sql.count(chr(10), 0, m.start())}: {m[0]} belongs only in {MODULE}"
        for at, what in row_locks(sql):
            yield f"{shown}:{line + sql.count(chr(10), 0, at)}: locks {what}; use share_row of {MODULE}"
    for node in ast.walk(tree) if tree else []:
        if isinstance(node, ast.Attribute):
            if ADVISORY.match(node.attr):
                yield f"{shown}:{node.lineno}: {node.attr} belongs only in {MODULE}"
            if node.attr == "with_for_update":
                yield f"{shown}:{node.lineno}: with_for_update() hides the table; write the statement as text"


def module_findings(raw: str) -> Iterator[str]:
    """What the module itself has to hold: one ``SharedRow`` for each of ROWS, each with a class number of its own."""
    numbers: dict[int, int] = {}
    held: set[str] = set()
    for node in ast.walk(ast.parse(raw, MODULE)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "SharedRow"):
            continue
        number = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
        if not isinstance(number, int):
            yield f"{MODULE}:{node.lineno}: write the class number as a number, as the first argument"
        elif number in numbers:
            yield f"{MODULE}:{node.lineno}: class {number} is used already, in line {numbers[number]}"
        else:
            numbers[number] = node.lineno
        held |= {what for _, text in texts(node) for _, what in row_locks(blanked(text))}
    yield from (f"{MODULE}: holds no SharedRow that locks {table}" for table in sorted(ROWS - held))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    root = ap.parse_args(argv).root.resolve()
    findings: list[str] = []
    count = 0
    for top in ("apps", "packages", "infra/local"):
        for path in sorted((root / top).rglob("*")):
            shown = path.relative_to(root).as_posix()
            kinds = {".py", ".sql", ".sh"} if top == "infra/local" else {".py", ".sql"}
            if path.suffix not in kinds or not path.is_file() or (top != "infra/local" and "".join(shown.split("/")[2:3]) in SKIP):
                continue
            count += 1
            try:
                raw = path.read_text(encoding="utf-8")
                findings += module_findings(raw) if shown == MODULE else scan(shown, raw)
            except (SyntaxError, UnicodeDecodeError) as exc:
                print(f"shared-rows: {shown} cannot be parsed: {exc}", file=sys.stderr)
                return 2
    if count == 0:
        print("shared-rows: NOTHING SCANNED; refusing to pass", file=sys.stderr)
        return 2
    if not (root / MODULE).is_file():
        findings.append(f"{MODULE}: is missing")
    for f in findings:
        print(f"FINDING {f}")
    print(f"shared-rows: {count} file(s) scanned, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
