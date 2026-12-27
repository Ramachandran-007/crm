#!/usr/bin/env python3
"""Recorded workflow histories are only ever added, and name no computer (S03-SEC-24, S03-SEC-48; N3-21, N3-29; SR-119).

``packages/orchestrator/tests/histories/<contract version>/<case>.json`` are the inputs of the replay test. This
repository is public.

Every file in the working tree:
  * has a path of that form, is a regular file, and is JSON with a non-empty list ``events``;
  * holds only identities from ``IDENTITIES``; the name of a sticky task queue starts with such an identity too;
  * holds no ``<process id>@<host name>`` (the SDK's default identity) and no path of a home folder, which names a person
    (the SDK writes such paths into ``stackTrace``);
  * holds no URL with ``user:password@``: failure messages repeat connection errors;
  * has an empty ``memo``, ``searchAttributes`` and ``header`` (SR-120): we set none, and a header can carry context from
    outside. One exception: ``workflow.patched`` writes the search attribute ``TemporalChangeVersion``. It is allowed with
    nothing beside it, and only with names like ``short_name_of_the_change`` that are written in a ``workflow.patched("…")``
    of the orchestrator's code (section 16 of the S03 security review).
Payloads are decoded before these checks.
Compared with the base, the merge base of HEAD and ``--base-ref`` (default ``origin/main``): every file that is there is
still here, unchanged.

A NOTICE replaces the comparison if the base cannot be found, unless ``--require-base`` is given (CI gives it). There may be
no file at all only as long as the orchestrator has no workflow code.

Exit codes: 0 clean; 1 findings; 2 workflow code without a single history, git not usable, or no base although required.
Usage: check_history_files.py [--root DIR] [--base-ref REF] [--require-base]
"""

from __future__ import annotations

import argparse
import ast
import base64
import binascii
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
HISTORIES = "packages/orchestrator/tests/histories"
SOURCE = "packages/orchestrator/src"
SHAPE = re.compile(r"\d+\.\d+\.\d+/[a-z0-9][a-z0-9_-]*\.json")
IDENTITIES = ("revenueos-relay", "revenueos-workflow-worker", "revenueos-activity-worker", "revenueos-monitor")
STICKY = re.compile(rf"(?:{'|'.join(IDENTITIES)})-[0-9a-f]{{32}}")
PID_AT_HOST = re.compile(r"\b\d+@[A-Za-z0-9]")
HOME = re.compile(r"/home/|/Users/|/root/|[A-Za-z]:\\+Users\\", re.I)
CREDENTIALS = re.compile(r"://[^\s\"'<>@]*:[^\s\"'<>]*@")
CONTEXT = {"memo", "upsertedmemo", "searchattributes", "header"}
NO_CONTEXT: tuple[Any, ...] = (None, {}, {"fields": {}}, {"indexedFields": {}})
PATCH_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
PATCH_METADATA = {"type": "S2V5d29yZExpc3Q=", "encoding": "anNvbi9wbGFpbg=="}  # KeywordList, json/plain
WORKFLOW_CODE = re.compile(r"^\s*(?:from\s+temporalio\s+import\s.*\bworkflow\b|(?:from|import)\s+temporalio\.workflow\b)", re.M)


def git(root: Path, *args: str) -> bytes | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def values(node: Any, where: str = "", key: str = "") -> Iterator[tuple[str, str, Any, dict[str, Any]]]:
    """(place, key, value, the object that holds it) of everything that is neither an object nor a list."""
    items = node.items() if isinstance(node, dict) else ((key, v) for v in node) if isinstance(node, list) else ()
    for name, value in items:
        place = f"{where}.{name}" if isinstance(node, dict) else where
        if isinstance(value, (dict, list)):
            yield from values(value, place, name)
        else:
            yield place, name, value, node if isinstance(node, dict) else {}


def patches_in_the_code(root: Path) -> set[str]:
    found = set()
    for path in (root / SOURCE).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if (
                isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                and isinstance(node.func, ast.Attribute) and node.func.attr == "patched"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "workflow"
            ):  # fmt: skip
                found.add(node.args[0].value)
    return found


def only_patch_names(value: Any, patches: set[str]) -> bool:
    """Exactly what the SDK writes for ``workflow.patched``, and nothing else in the object."""
    match value:
        case {"indexedFields": {"TemporalChangeVersion": {"metadata": metadata, "data": str(data), **rest3}, **rest2}, **rest1}:
            if rest1 or rest2 or rest3 or metadata != PATCH_METADATA:
                return False
        case _:
            return False
    try:
        names = json.loads(base64.b64decode(data, validate=True))
    except ValueError:
        return False
    return isinstance(names, list) and bool(names) and all(
        isinstance(n, str) and PATCH_NAME.fullmatch(n) and n in patches for n in names
    )


def context(node: Any, patches: set[str], where: str = "") -> Iterator[str]:
    """The place of every memo, search attribute and header that is not empty, except for the names of our patches."""
    for name, value in node.items() if isinstance(node, dict) else (("", v) for v in node) if isinstance(node, list) else ():
        place = f"{where}.{name}" if name else where
        if name.replace("_", "").lower() in CONTEXT and value not in NO_CONTEXT:
            if name != "searchAttributes" or not only_patch_names(value, patches):
                yield place
        yield from context(value, patches, place)


def readings(value: str) -> Iterator[str]:
    """The text itself, and what it says when it is read as base64 and then as JSON (which may hide ``/`` and ``:``)."""
    yield value
    try:
        text = base64.b64decode(value, validate=True).decode("utf-8")
    except (binascii.Error, ValueError):
        return
    yield text
    try:
        inner = json.loads(text)
    except ValueError:
        return
    for leaf in [inner] if isinstance(inner, str) else [v for _, _, v, _ in values(inner)]:
        if isinstance(leaf, str) and leaf != value:
            yield from readings(leaf)


def content_findings(raw: bytes, patches: set[str]) -> Iterator[str]:
    """Never repeats a value: it may be the very name that must not be published."""
    try:
        doc = json.loads(raw)
    except ValueError:  # also a file that is not UTF-8
        yield "is not JSON"
        return
    if not isinstance(doc, dict) or not isinstance(doc.get("events"), list) or not doc["events"]:
        yield "has no list of events"
        return
    for place in context(doc, patches):
        yield f"{place}: must be empty, or hold only the names of our patches (SR-120)"
    for place, key, value, holder in values(doc):
        if key.lower().endswith("identity") and value not in IDENTITIES:
            yield f"{place}: an identity that is not on the fixed list (SR-119)"
        if key == "name" and holder.get("kind") == "TASK_QUEUE_KIND_STICKY" and not STICKY.fullmatch(str(value)):
            yield f"{place}: a sticky task queue that is not named after a fixed identity (SR-119)"
        if isinstance(value, str):
            for text in readings(value):
                if PID_AT_HOST.search(text):
                    yield f"{place}: a process ID with a host name (SR-119)"
                if HOME.search(text):
                    yield f"{place}: the path of a home folder"
                if CREDENTIALS.search(text):
                    yield f"{place}: a URL with a user name and a password"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--base-ref", default="origin/main")
    ap.add_argument("--require-base", action="store_true", help="fail if the merge base cannot be found")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    findings: list[str] = []
    top = root / HISTORIES
    links = [p for p in (top, *top.parents) if p != root and root in p.parents and p.is_symlink()]
    findings += [f"{p.relative_to(root).as_posix()}: is a symbolic link" for p in links]

    try:
        patches = patches_in_the_code(root)
    except (SyntaxError, UnicodeDecodeError) as exc:
        print(f"history-files: the workflow code cannot be parsed: {exc}", file=sys.stderr)
        return 2
    files = {}
    for path in sorted(top.rglob("*")) if not links else []:
        shown = path.relative_to(root).as_posix()
        if path.is_symlink():
            findings.append(f"{shown}: is a symbolic link")
        elif not path.is_dir():
            files[shown] = path.read_bytes()
            if not SHAPE.fullmatch(path.relative_to(top).as_posix()):
                findings.append(f"{shown}: the path must be <contract version>/<case>.json")
            findings += [f"{shown}: {why}" for why in dict.fromkeys(content_findings(files[shown], patches))]

    merge_base = git(root, "merge-base", "HEAD", args.base_ref)
    if merge_base:
        base = merge_base.decode().strip()
        listed = git(root, "ls-tree", "-r", "-z", "--name-only", "--full-tree", base, "--", HISTORIES)
        if listed is None:
            print(f"history-files: cannot read the base {base[:12]}", file=sys.stderr)
            return 2
        for shown in listed.decode("utf-8", "surrogateescape").split("\0")[:-1]:
            if shown not in files:
                findings.append(f"{shown}: a recorded history was removed")
            elif files[shown] != git(root, "show", f"{base}:{shown}"):
                findings.append(f"{shown}: a recorded history was changed; record a new file instead")
        print(f"history-files: compared with the base {base[:12]}")
    elif args.require_base:
        print(f"history-files: no merge base of HEAD and {args.base_ref}; --require-base was given", file=sys.stderr)
        return 2
    else:
        print(f"NOTICE history-files: no merge base of HEAD and {args.base_ref}; comparison SKIPPED, not passed")

    for f in findings:
        print(f"FINDING {f}")
    print(f"history-files: {len(files)} file(s), {len(findings)} finding(s)")
    if not files and any(WORKFLOW_CODE.search(p.read_text(encoding="utf-8")) for p in (root / SOURCE).rglob("*.py")):
        print("history-files: there is workflow code but no recorded history; refusing to pass", file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
