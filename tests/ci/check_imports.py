#!/usr/bin/env python3
"""Import rules: packages stay in their place, workflow code has no side door (S03-SEC-56, S03-SEC-21, N3-20; S04).

Rule 1. A package is imported only where ``ONLY_IN`` says. Scanned: every ``*.py`` under ``apps/`` and ``packages/``, tests
included; a package may import itself.
  * ``temporalio`` and ``revenueos_orchestrator`` (which loads it): ``packages/orchestrator`` and ``apps/workers``. In those
    two members a bare ``import temporalio`` and ``from temporalio import *`` are refused: every use names its submodule.
  * ``packages/agents`` runs one activity, so it may import what ``AGENT_TEMPORAL`` lists and nothing else of Temporal: no
    client, no worker, no workflow. Its tests may use ``temporalio.testing`` too.
  * ``revenueos_agents``, the model port: ``apps/workers`` only (S04 design section 4.1).
  * ``revenueos_usage`` and ``revenueos_policy`` do not import each other (S04 design section 18), and ``packages/agents``
    imports neither. Who may import them is who declares them in its ``pyproject.toml``.

Rule 2. Workflow code is deterministic. A *workflow module* is a source file of those two members that imports
``temporalio.workflow``; whatever uses ``temporalio.workflow`` in another way, such as a class with its ``defn``, is
refused. The workflow module, and every module of the same member that it imports, may import only what
``WORKFLOW_IMPORTS`` lists: so no database, no persistence package, no network, clock, random or file module, and no
Temporal client. An activity is therefore called by its name, never by importing its function.
``revenueos_contracts`` is a leaf: its own test ``test_contracts_are_pure`` keeps it pure.
Also refused in workflow code: ``__import__``, ``eval``, ``exec``, ``compile``, ``open`` and ``input``; the network,
subprocess and thread functions of ``asyncio``; the clock (``now``, ``utcnow``, ``today``), except ``workflow.now``; and
``import *``.

Rule 3. The sandbox stays on, everywhere in the two members: no ``unsandboxed``, no ``sandbox_unrestricted``, no
``UnsandboxedWorkflowRunner``, no ``sandboxed=False``; and only the modules in ``PASS_THROUGH`` may be passed through.

Exit codes: 0 clean; 1 findings (file:line); 2 nothing to scan, a file that cannot be parsed, or an orchestrator that
has code but no workflow class (the check would look at nothing).
Usage: check_imports.py [--root DIR]
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPORAL_MEMBERS = ("packages/orchestrator", "apps/workers")
AGENT_TEMPORAL = ("temporalio.activity", "temporalio.exceptions")
# Top module -> the members that may import it, besides the package itself.
ONLY_IN = {
    "temporalio": TEMPORAL_MEMBERS,
    "revenueos_orchestrator": TEMPORAL_MEMBERS,
    "revenueos_agents": ("apps/workers",),
    "revenueos_usage": ("apps/api", "packages/orchestrator"),
    "revenueos_policy": ("apps/workers", "packages/orchestrator"),
}
# A name allows its submodules too, except for temporalio, where each module is named.
WORKFLOW_IMPORTS = (
    "__future__", "asyncio", "collections", "dataclasses", "datetime", "enum", "typing", "revenueos_contracts",
)
WORKFLOW_TEMPORAL = {"temporalio.workflow", "temporalio.common", "temporalio.exceptions"}
PASS_THROUGH = ("revenueos_contracts", "revenueos_orchestrator", "pydantic")
NO_SANDBOX = {"unsandboxed", "sandbox_unrestricted", "UnsandboxedWorkflowRunner", "with_passthrough_all_modules"}
NO_CALLS = {"__import__", "eval", "exec", "compile", "open", "input"}
# By name, on whatever object: the loop has most of them as well.
NO_ASYNCIO = {
    "open_connection", "open_unix_connection", "start_server", "start_unix_server", "create_connection", "create_server",
    "create_unix_connection", "create_unix_server", "create_datagram_endpoint", "connect_accepted_socket", "start_tls",
    "getaddrinfo", "getnameinfo", "sock_connect", "streams", "connect_read_pipe", "connect_write_pipe",
    "create_subprocess_exec", "create_subprocess_shell", "subprocess_exec", "subprocess_shell", "subprocess",
    "to_thread", "run_in_executor", "run_coroutine_threadsafe",
}
CLOCK = {"now", "utcnow", "today"}
SKIP = {"__pycache__", ".venv", "node_modules"}


def under(name: str, tops: tuple[str, ...]) -> bool:
    return any(name == top or name.startswith(top + ".") for top in tops)


def imports(tree: ast.AST, package: str) -> Iterator[tuple[int, str]]:
    """Every imported name, absolute: ``from a import b`` gives ``a.b``, since b may be a module. Also dynamic imports."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                base = ".".join([*parts[: len(parts) - node.level + 1], *([base] if base else [])])
            yield from ((node.lineno, f"{base}.{a.name}") for a in node.names)
        elif isinstance(node, ast.Call) and node.args:
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            first = node.args[0]
            if called in {"import_module", "__import__"} and isinstance(first, ast.Constant):
                yield node.lineno, str(first.value)


def dotted(node: ast.AST) -> str:
    """``a.b.c`` as text; empty if it does not start with a plain name."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.insert(0, node.attr)
        node = node.value
    return ".".join([node.id, *parts]) if isinstance(node, ast.Name) else ""


class Module:
    def __init__(self, path: Path, name: str, root: Path) -> None:
        self.path, self.name = path, name
        self.shown = path.relative_to(root).as_posix()
        self.tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        self.package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        self.imports = sorted(set(imports(self.tree, self.package)))
        self.bound: dict[str, str] = {}  # local name -> what it stands for
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                self.bound |= {a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0]
                               for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                full = [name for _, name in imports(ast.Module([node], []), self.package)]
                self.bound |= {a.asname or a.name: name for a, name in zip(node.names, full, strict=True)}
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if (value := dotted(node.value)) and value.split(".")[0] != node.targets[0].id:
                    self.bound.setdefault(node.targets[0].id, value)

    @property
    def is_workflow(self) -> bool:
        return any(under(name, ("temporalio.workflow",)) for _, name in self.imports)


def meaning(m: Module, name: str, modules: dict[str, Module]) -> str:
    """The full name behind a local one, also through assignments and through our own modules that pass it on."""
    for _ in range(20):  # a cycle of names ends here
        head, _, rest = name.partition(".")
        if head not in m.bound:
            return name
        full = m.bound[head] + (f".{rest}" if rest else "")
        parts = full.split(".")
        own = next((i for i in range(len(parts) - 1, 0, -1) if ".".join(parts[:i]) in modules), 0)
        if own:
            m, full = modules[".".join(parts[:own])], ".".join(parts[own:])
        elif full.split(".")[0] not in m.bound or m.bound[full.split(".")[0]] == full.split(".")[0]:
            return full
        name = full
    return name


def names_used(m: Module) -> Iterator[tuple[ast.expr, str]]:
    """Every ``a.b.c`` in the file, the longest form only."""
    inner = {id(n.value) for n in ast.walk(m.tree) if isinstance(n, ast.Attribute)}
    for node in ast.walk(m.tree):
        if isinstance(node, (ast.Attribute, ast.Name)) and id(node) not in inner and (name := dotted(node)):
            yield node, name


def workflow_classes(m: Module, modules: dict[str, Module]) -> list[int]:
    """The lines of the classes that carry ``temporalio.workflow.defn``, or a ``defn`` that cannot be traced."""
    found = []
    for node in ast.walk(m.tree):
        for deco in node.decorator_list if isinstance(node, ast.ClassDef) else ():
            name = dotted(deco.func if isinstance(deco, ast.Call) else deco)
            if meaning(m, name, modules).rpartition(".")[2] == "defn":
                found.append(node.lineno)
    return found


def sources(root: Path, tops: tuple[str, ...]) -> list[Path]:
    return [
        f for top in tops for f in sorted((root / top).rglob("*.py")) if not SKIP & set(f.relative_to(root).parts)
    ]


def place_findings(m: Module, member: str, in_src: bool) -> Iterator[str]:
    """Rule 1."""
    for line, name in m.imports:
        top = name.split(".")[0]
        where = ONLY_IN.get(top, (member,))
        if member in where or f"packages/{top.removeprefix('revenueos_')}" == member:
            continue
        if member == "packages/agents" and under(name, AGENT_TEMPORAL if in_src else (*AGENT_TEMPORAL, "temporalio.testing")):
            continue
        more = f"; packages/agents may use {' and '.join(AGENT_TEMPORAL)}" if top == "temporalio" else ""
        yield f"{m.shown}:{line}: {name} may be imported only in {' and '.join(where)}{more}"


def sandbox_findings(m: Module) -> Iterator[str]:
    for node in ast.walk(m.tree):
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
        if name in NO_SANDBOX:
            yield f"{m.shown}:{node.lineno}: sandbox: {name} is not allowed"
        if isinstance(node, ast.ImportFrom):
            yield from (
                f"{m.shown}:{node.lineno}: sandbox: {a.name} is not allowed" for a in node.names if a.name in NO_SANDBOX
            )
        if isinstance(node, ast.keyword) and node.arg == "sandboxed" and not (
            isinstance(node.value, ast.Constant) and node.value.value is True
        ):
            yield f"{m.shown}:{node.value.lineno}: sandbox: sandboxed= must be True or left out"
        if isinstance(node, ast.keyword) and node.arg == "passthrough_modules":
            yield f"{m.shown}:{node.value.lineno}: sandbox: use with_passthrough_modules with plain names"
        if isinstance(node, ast.With) and any("imports_passed_through" in ast.dump(i.context_expr) for i in node.items):
            for line, name in sorted({i for part in node.body for i in imports(part, m.package)}):
                if not under(name, PASS_THROUGH):
                    yield f"{m.shown}:{line}: sandbox: {name} may not be passed through"
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "with_passthrough_modules":
            for arg in node.args:
                if not (isinstance(arg, ast.Constant) and under(str(arg.value), PASS_THROUGH)):
                    yield f"{m.shown}:{arg.lineno}: sandbox: only {', '.join(PASS_THROUGH)} may be passed through"


def workflow_findings(start: Module, modules: dict[str, Module]) -> Iterator[str]:
    """``start`` and everything of our own it loads. Importing ``a.b.c`` also runs ``a`` and ``a.b``."""
    todo, seen = [start.name], {start.name}
    while todo:
        m = modules[todo.pop()]
        for line, name in m.imports:
            parts = name.split(".")
            own = [p for i in range(1, len(parts) + 1) if (p := ".".join(parts[:i])) in modules]
            if own:
                todo += [p for p in own if p not in seen]
                seen.update(own)
            elif name.endswith(".*") or (under(name, ("asyncio",)) and set(parts) & NO_ASYNCIO) or not (
                under(name, WORKFLOW_IMPORTS)
                or name in WORKFLOW_TEMPORAL
                or name.rpartition(".")[0] in WORKFLOW_TEMPORAL
            ):
                yield f"{m.shown}:{line}: workflow code may not import {name} (workflow {start.shown})"
        for node in ast.walk(m.tree):
            why = ""
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in NO_CALLS:
                why = f"call {node.func.id}"
            elif isinstance(node, ast.Attribute) and node.attr in NO_ASYNCIO:
                why = f"use {node.attr}"
            elif isinstance(node, ast.Attribute) and node.attr in CLOCK and under(
                meaning(m, dotted(node), modules), ("datetime",)
            ):
                why = f"read the clock with {node.attr}; use workflow.now()"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CLOCK and not under(
                meaning(m, dotted(node.func), modules), ("temporalio.workflow",)
            ):
                why = f"read the clock with {node.func.attr}(); use workflow.now()"
            if why:
                yield f"{m.shown}:{node.lineno}: workflow code may not {why} (workflow {start.shown})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    root = ap.parse_args(argv).root.resolve()
    findings: list[str] = []
    files = sources(root, ("apps", "packages"))
    modules: dict[str, Module] = {}
    try:
        for path in files:
            member = "/".join(path.relative_to(root).parts[:2])
            parts = path.relative_to(root).with_suffix("").parts
            in_src = parts[2] == "src"
            name = ".".join(parts[3:] if in_src else parts).removesuffix(".__init__")
            m = Module(path, name, root)
            findings += place_findings(m, member, in_src)
            if member not in TEMPORAL_MEMBERS:
                continue
            findings += [
                f"{m.shown}:{line}: name the submodule of temporalio that is used"
                for line, name in m.imports if name in {"temporalio", "temporalio.*"}
            ]
            if in_src:
                modules[name] = m
                findings += sandbox_findings(m)
    except (SyntaxError, UnicodeDecodeError) as exc:
        print(f"import-check: cannot be parsed: {exc}", file=sys.stderr)
        return 2
    workflows = [m for m in modules.values() if m.is_workflow]
    classes = 0
    for m in modules.values():
        lines = workflow_classes(m, modules)
        classes += len(lines)
        if not m.is_workflow:
            lines += [n.lineno for n, name in names_used(m) if under(meaning(m, name, modules), ("temporalio.workflow",))]
            findings += [f"{m.shown}:{line}: a workflow outside a workflow module; import temporalio.workflow by name"
                         for line in lines]
    for m in workflows:
        findings += workflow_findings(m, modules)
    findings = sorted(set(findings))
    for f in findings:
        print(f"FINDING {f}")
    print(f"import-check: {len(files)} file(s), {len(workflows)} workflow module(s), {classes} workflow class(es), "
          f"{len(findings)} finding(s)")
    if not files:
        print("import-check: NOTHING SCANNED; refusing to pass", file=sys.stderr)
        return 2
    code = [m for m in modules.values() if m.name.startswith("revenueos_orchestrator.")]
    if code and not classes:
        print("import-check: the orchestrator has code but no workflow class; refusing to pass", file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
