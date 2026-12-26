#!/usr/bin/env python3
"""One writer of goal state and events (S03_WORKFLOW_DESIGN.md section 4.4, S03-SEC-19).

Only ``packages/persistence/src/revenueos_persistence/goal_writes.py`` may change a row of ``goals`` or add a row to
``domain_events`` or ``outbox_events``. Scanned: the SQL text, also as bytes, in ``*.py`` and ``*.sql`` under ``apps/``
and ``packages/``. Not scanned: ``seed.py``, the migrations, and each member's own tests, which are exactly
``apps/<member>/tests/`` and ``packages/<member>/tests/``. A folder ``tests`` anywhere else is
scanned: it could be shipped.

A finding is, outside that module:
  * ``UPDATE goals``, ``DELETE FROM goals``, ``MERGE INTO goals``, ``TRUNCATE goals``;
  * ``INSERT INTO``, ``MERGE INTO`` or ``COPY`` with ``domain_events`` or ``outbox_events``;
  * a write whose table name is filled in later (``f"INSERT INTO {table} …"``): it could be any table, so the statement
    has to name it;
  * SQLAlchemy's own write builders, which name no table that this check can read: ``insert``, ``update``, ``delete`` and
    ``merge`` of any ``sqlalchemy`` module, their classes ``Insert``, ``Update`` and ``Delete``, and ``.insert()``,
    ``.update()`` and ``.delete()`` without arguments;
  * ``sqlalchemy.orm``, which writes without any statement in the source, and ``from sqlalchemy import *``;
  * a call of a function or procedure that a migration creates; a migration has to write out the name of each;
  * in ``packages/orchestrator``: any write except ``INSERT INTO goal_operations`` (review section 1.9).
The module itself must exist and hold all three statements, so that the check cannot look in the wrong place.
Not detected: SQL whose verb is put together at run time (accepted in section 7 of the S03 security review).

``--before-t3`` is for commits made before S03-T3 adds the module: it tolerates the findings in ``store.py`` and the
missing module, and nothing else. It refuses to run once the module exists.

Exit codes: 0 clean; 1 findings (file:line); 2 nothing to scan, a file that cannot be parsed, or ``--before-t3`` too late.
Usage: check_one_writer.py [--root DIR] [--before-t3]
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PERSISTENCE = "packages/persistence/src/revenueos_persistence"
WRITER = f"{PERSISTENCE}/goal_writes.py"
MIGRATIONS = f"{PERSISTENCE}/migrations/"
EXCEPT = (f"{PERSISTENCE}/seed.py", MIGRATIONS)
BEFORE_T3 = ("apps/api/src/revenueos_api/store.py:", f"{WRITER}:")
SKIP = {"tests", ".venv", "node_modules"}  # only directly in the folder of a member
METHODS = {"insert", "update", "delete"}
BUILDERS = METHODS | {"merge", "Insert", "Update", "Delete", "Merge"}

HOLE = "\N{REPLACEMENT CHARACTER}"  # stands for a value that is filled in later
TABLE = r"(?:ONLY\s+)?(?:\"?\w+\"?\s*\.\s*)?\"?(?P<table>\w+|[" + HOLE + r"{%])"
# "FOR UPDATE", "ON UPDATE" and "DO UPDATE" are not statements; "BEFORE UPDATE ON" and "UPDATE SET" name no table.
WRITE = re.compile(
    r"(?<!FOR )(?<!KEY )(?<!ON )(?<!DO )\b(?P<verb>UPDATE|DELETE\s+FROM|MERGE\s+INTO|INSERT\s+INTO|TRUNCATE(?:\s+TABLE)?|COPY)\s+"
    + TABLE,
    re.I,
)
CREATED = re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\s+" + TABLE, re.I)
GOALS = {"UPDATE", "DELETE FROM", "MERGE INTO", "TRUNCATE"}
EVENTS = {"INSERT INTO", "MERGE INTO", "COPY"}
REQUIRED = {("UPDATE", "goals"), ("INSERT INTO", "domain_events"), ("INSERT INTO", "outbox_events")}


def text_of(node: ast.AST) -> str | None:
    """The text of a string expression, with a hole for each part that is not a constant. None if it is no string."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bytes):  # psycopg runs bytes as SQL
            return node.value.decode("utf-8", errors="replace")
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else HOLE for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = text_of(node.left), text_of(node.right)
        return None if left is None and right is None else (left or HOLE) + (right or HOLE)
    return None


def texts(tree: ast.AST) -> Iterator[tuple[int, str]]:
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and n.body and isinstance(n.body[0], ast.Expr)
    }
    todo: list[ast.AST] = [tree]
    while todo:  # not ast.walk: a part of a longer text must not be read again by itself
        node = todo.pop()
        if id(node) in docs:
            continue
        if (text := text_of(node)) is not None:
            yield getattr(node, "lineno", 0), text
        else:
            todo += ast.iter_child_nodes(node)


def writes(line: int, sql: str) -> Iterator[tuple[int, str, str]]:
    """(line, verb, table) of every write statement in one text. SQL comments are blanked, line breaks kept."""
    sql = re.sub(r"--[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), sql, flags=re.S)
    for m in WRITE.finditer(sql):
        verb = " ".join(m["verb"].upper().split()).removesuffix(" TABLE")
        table = m["table"].lower()
        if not (verb == "UPDATE" and table in {"on", "set", "of", "or"}):
            yield line + sql.count("\n", 0, m.start()), verb, table


def dotted(node: ast.AST) -> list[str]:
    """``a.b.c`` as its parts; empty if it does not start with a plain name."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.insert(0, node.attr)
        node = node.value
    return [node.id, *parts] if isinstance(node, ast.Name) else []


def sqlalchemy_findings(tree: ast.AST, shown: str, functions: set[str]) -> Iterator[str]:
    names: set[str] = set()  # what this file calls the things it imports from sqlalchemy
    for node in ast.walk(tree):
        found: list[str] = []
        if isinstance(node, ast.Import):
            found = [a.name for a in node.names]
            names |= {a.asname or "sqlalchemy" for a in node.names if a.name.split(".")[0] == "sqlalchemy"}
        elif isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] == "sqlalchemy":
            found = [f"{node.module}.{a.name}" for a in node.names]
            names |= {a.asname or a.name for a in node.names}
            for a in node.names:
                if a.name in BUILDERS:
                    yield f"{shown}:{node.lineno}: SQLAlchemy {a.name}() hides the table; write the statement as text"
                if a.name == "*":
                    yield f"{shown}:{node.lineno}: name what is imported from {node.module}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found = [node.value]  # import_module("sqlalchemy.orm")
        if any(f == "sqlalchemy.orm" or f.startswith("sqlalchemy.orm.") for f in found):
            yield f"{shown}:{getattr(node, 'lineno', 0)}: sqlalchemy.orm writes without a statement that can be read here"
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            known = (dotted(node) or [""])[0] in names
            if known and node.attr in BUILDERS:
                yield f"{shown}:{node.lineno}: SQLAlchemy {node.attr}() hides the table; write the statement as text"
            if known and node.attr == "orm":
                yield f"{shown}:{node.lineno}: sqlalchemy.orm writes without a statement that can be read here"
            if known and node.attr.lower() in functions:
                yield f"{shown}:{node.lineno}: calls {node.attr}, which a migration creates"
        if (
            isinstance(node, ast.Call) and not node.args and not node.keywords and isinstance(node.func, ast.Attribute)
            and node.func.attr in METHODS
        ):
            yield f"{shown}:{node.lineno}: .{node.func.attr}() without arguments hides the table; write the statement as text"


def created_functions(root: Path) -> tuple[set[str], list[str]]:
    """The functions and procedures that the migrations create, and a finding for each whose name cannot be read."""
    functions: set[str] = set()
    findings = []
    for path in sorted((root / MIGRATIONS).rglob("*")):
        if path.suffix not in {".py", ".sql"}:
            continue
        raw = path.read_text(encoding="utf-8")
        for line, text in texts(ast.parse(raw, str(path))) if path.suffix == ".py" else [(1, raw)]:
            for m in CREATED.finditer(text):
                if m["table"] in {HOLE, "{", "%"}:
                    at = f"{path.relative_to(root).as_posix()}:{line + text.count(chr(10), 0, m.start())}"
                    findings.append(f"{at}: creates a function whose name is filled in later; name it")
                else:
                    functions.add(m["table"].lower())
    return functions, findings


def scan(path: Path, shown: str, functions: set[str]) -> tuple[list[str], set[tuple[str, str]]]:
    raw = path.read_text(encoding="utf-8")
    findings: list[str] = []
    if path.suffix == ".py":
        tree = ast.parse(raw, str(path))
        sql = list(texts(tree))
        findings += dict.fromkeys(sqlalchemy_findings(tree, shown, functions))
    else:
        sql = [(1, raw)]
    found = [w for line, text in sql for w in writes(line, text)]
    if shown == WRITER:
        inside = {(verb, table) for _, verb, table in found}
        if ("INSERT INTO", HOLE) in inside and path.suffix == ".py":  # a helper here may take the table as a constant
            inside |= {("INSERT INTO", text) for _, text in texts(tree)}
        return [], inside
    if functions:
        call = re.compile(rf"\b({'|'.join(sorted(functions))})\"?\s*\(", re.I)
        for line, text in sql:
            findings += [
                f"{shown}:{line + text.count(chr(10), 0, m.start())}: calls {m[1]}, which a migration creates"
                for m in call.finditer(text)
            ]
    for line, verb, table in found:
        if table in {HOLE, "{", "%"}:
            findings.append(f"{shown}:{line}: {verb} with a table name that is filled in later; name the table")
        elif (table == "goals" and verb in GOALS) or (table in {"domain_events", "outbox_events"} and verb in EVENTS):
            findings.append(f"{shown}:{line}: {verb} {table} belongs only in {WRITER}")
        elif shown.startswith("packages/orchestrator/") and (verb, table) != ("INSERT INTO", "goal_operations"):
            findings.append(f"{shown}:{line}: {verb} {table}: the orchestrator writes only goal_operations itself")
    return findings, set()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--before-t3", action="store_true", help="tolerate what S03-T3 removes; refused after it")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if args.before_t3 and (root / WRITER).exists():
        print(f"one-writer: {WRITER} exists; remove BEFORE_T3=1 where this check is called", file=sys.stderr)
        return 2
    in_writer: set[tuple[str, str]] = set()
    count = 0
    try:
        functions, findings = created_functions(root)
    except (SyntaxError, UnicodeDecodeError) as exc:
        print(f"one-writer: a migration cannot be parsed: {exc}", file=sys.stderr)
        return 2
    for top in ("apps", "packages"):
        for path in sorted((root / top).rglob("*")):
            shown = path.relative_to(root).as_posix()
            member_folder = "".join(shown.split("/")[2:3])  # apps/<member>/<this>/…
            if path.suffix not in {".py", ".sql"} or member_folder in SKIP or shown.startswith(EXCEPT):
                continue
            count += 1
            try:
                found, inside = scan(path, shown, functions)
            except (SyntaxError, UnicodeDecodeError) as exc:
                print(f"one-writer: {shown} cannot be parsed: {exc}", file=sys.stderr)
                return 2
            findings += found
            in_writer |= inside
    if count == 0:
        print("one-writer: NOTHING SCANNED; refusing to pass", file=sys.stderr)
        return 2
    findings += [f"{WRITER}: does not hold {verb} {table}" for verb, table in sorted(REQUIRED - in_writer)]
    if args.before_t3:
        for f in findings:
            if f.startswith(BEFORE_T3):
                print(f"TOLERATED before S03-T3: {f}")
        findings = [f for f in findings if not f.startswith(BEFORE_T3)]
    for f in findings:
        print(f"FINDING {f}")
    print(f"one-writer: {count} file(s) scanned, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
