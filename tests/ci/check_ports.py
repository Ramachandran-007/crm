#!/usr/bin/env python3
"""No fixed port of a test stack lies where the system takes ports for outgoing connections (SR-131).

Linux gives an outgoing connection a local port from 32768 to 60999 (macOS, Windows: 49152 to 65535). A stack whose fixed
port lies there sometimes cannot start. Checked:
  * ``infra/local/test-ports.sh``: every fixed port is in 25000 to 29999, used once, and not known for another service;
    the block for random ports lies below them;
  * no other file brings such a port back: the Makefile, the workflows, ``infra/``, ``tests/`` and all of ``apps/`` and
    ``packages/``;
  * the ports of the developer's own stack stand where they belong (``OWN_FILES``). Elsewhere a text may name them, to refuse
    them for example, but no line may give one of them to something. The same holds for SQLSTATE codes, which look like
    ports: not on a line that publishes or sets one (SR-141);
  * a file that repeats a number of the ports file, because it cannot read it, has the same number;
  * no test asks the system for a port (port 0) to hand it to another process: that port lies in the same range. It
    takes one from ``infra/local/free_test_port.py``. A program that listens on its own port 0 is left alone;
  * this machine does not take the fixed ports for outgoing connections either.

How port 0 is judged: a socket bound to it must listen in the same class or function, a ``create_server`` must accept
there, and its port must not leave the function: by ``return`` or ``yield``, through the environment, or as an attribute. In
a class, an attribute is where a listener keeps its own port; there only a method that closes the socket again hands it on.

This reads the text only; it is a guard against habit, not proof. Known limits (SR-141): a bare number in a test module or
in ``apps/`` and ``packages/`` with no word about a port on its line or the one before is not seen (``SERVER = 5…``), nor is a
URL with a port of the developer's stack, nor a port of the system (port 0) that a test hands to another process as an
argument (``run([…, "--port", str(port)])``). Who meets one gets a stack that does not start, never a wrong result.

``infra/local/.env`` is never opened. A number counts as a port if its line, or the one before, speaks of a port or an
address; in ``infra/``, ``tests/fixtures/``, the Makefile and the workflows every number counts.
Exit codes: 0 clean; 1 findings; 2 no usable ports file.
Usage: check_ports.py [--root DIR] [--range-file FILE]
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PORTS = "infra/local/test-ports.sh"
RANGE = Path("/proc/sys/net/ipv4/ip_local_port_range")
FIRST, LAST = 25000, 29999
LOWEST_OUTGOING, HIGHEST = 32768, 65534  # 65535 is only ever the upper limit in a comparison
LOCAL_STACK = {55432, 57233, 58233}
# The files of the developer's own stack, and those that try out what happens if a test stack is given its ports.
OWN_FILES = {"infra/local/docker-compose.yml", "infra/local/.env.example", "infra/local/README.md"}
REFUSAL_TESTS = {"infra/local/rotation_selftest.py", "tests/ci/test_fi_stack_refusals.py", "tests/ci/test_s03_source_checks.py"}
# The limits of the ranges themselves, and the SQLSTATE codes that tests and code name.
NO_PORTS = {32768, 49152, 60999, 40001, 42501, 42601, 53300, 55000, 57014}
# Ports from 25000 to 29999 that a developer's machine may well use: CockroachDB, MongoDB, RethinkDB, NX, Kafka in Docker ...
KNOWN = {25565, 25672, 26257, 26379, *range(27000, 27010), 27015, 27017, 27018, 27019, 28000, 28001, 28015, 28017, 28080, 29000, 29092}
# Files that cannot read the ports file repeat these: the variable, and the name there.
REPEATED = {"REVENUEOS_GATE_PG_PORT": "GATE_PG_PORT", "REVENUEOS_GATE_TEMPORAL_PORT": "GATE_TEMPORAL_PORT",
            "REVENUEOS_GATE_API_PORT": "GATE_API_PORT", "REVENUEOS_FI_PG_PORT": "FI_PG_PORT",
            "REVENUEOS_FI_API_PORT": "FI_API_PORT", "REVENUEOS_FI_FAULTY_PORT": "FI_FAULTY_PORT"}
TOPS = (".github", "infra", "tests", "apps", "packages")
EVERY_NUMBER = ("Makefile", ".github/", "infra/", "tests/fixtures/")
SKIP_DIRS = {".venv", "artifacts", "__pycache__", "node_modules", ".state", ".pytest_cache", "histories"}
NUMBER = re.compile(r"(?<![\w.])\d{5}(?!\w|\.\d)")
CONTEXT = re.compile(r"(?i)(?<![a-z])ports?(?![a-z])|127\.0\.0\.1|localhost|://")
PORT_ZERO = re.compile(r"\b(?:bind|create_server)\(\(.*?, ?0\)")  # in a shell script or a Makefile
# A line that gives the number to something: published ``N:5432``, ``published: N``, the default ``:-N``, ``some_port=N``,
# ``"port": N``, ``--port N``.
GIVEN = (r"(?<![\w.]){n}\}?[\"']?:\d", r"published[\"']?\s*:\s*[\"']?{n}\b", r":-{n}\b",
         r"(?i:port)\w*[\"']?(?:\s*:\s*\w+)?\s*(?:=|:)\s*[\"']?{n}\b", r"--[\w-]*port[\"']?[\s,=]+[\"']?{n}\b")
REPEAT = re.compile(rf"\b({'|'.join(REPEATED)})(?::-|=)(\d+)")


def files(root: Path) -> Iterator[Path]:
    if (root / "Makefile").is_file():
        yield root / "Makefile"
    for top in TOPS:
        for folder, dirs, names in os.walk(root / top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info"))
            yield from (Path(folder) / n for n in sorted(names) if n != ".env")


def check_ports_file(text: str) -> tuple[dict[str, int], list[str]]:
    ports: dict[str, int] = {}
    findings: list[str] = []
    block = re.search(r"(?m)^RANDOM_PORTS=\((\d+) (\d+)\)", text)
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r"([A-Z0-9_]+_PORT)=(\d+)", line)
        if not m or m[1].startswith("OLD_"):
            continue
        name, port, at = m[1], int(m[2]), f"{PORTS}:{n}"
        if not FIRST <= port <= LAST:
            findings.append(f"{at}: {name}={port} is not in {FIRST} to {LAST}")
        if port in KNOWN:
            findings.append(f"{at}: {name}={port} is known for another service")
        findings += [f"{at}: {other} has the same port as {name}" for other, p in ports.items() if p == port]
        ports[name] = port
    if not block or not 20000 <= int(block[1]) < int(block[2]) < FIRST:
        findings.append(f"{PORTS}:0: the block for random ports (RANDOM_PORTS) must lie in 20000 to {FIRST - 1}")
    return ports, findings


def may_stand(name: str, line: str, number: int) -> bool:
    if number not in LOCAL_STACK | NO_PORTS:
        return False
    if number in LOCAL_STACK and name in OWN_FILES | REFUSAL_TESTS:
        return True
    return not any(re.search(g.replace("{n}", str(number)), line) for g in GIVEN)


def check_file(name: str, text: str, ports: dict[str, int]) -> list[str]:
    findings = []
    every = name.startswith(EVERY_NUMBER)
    before = ""
    for n, line in enumerate(text.splitlines(), 1):
        if every or CONTEXT.search(line) or CONTEXT.search(before):
            for number in {int(x) for x in NUMBER.findall(line)}:
                if LOWEST_OUTGOING <= number <= HIGHEST and not may_stand(name, line, number):
                    findings.append(f"{name}:{n}: port {number} lies where the system takes ports for outgoing connections "
                                    f"(SR-131); use {FIRST} to {LAST}, see {PORTS}")
        if every:
            for variable, value in REPEAT.findall(line):
                want = ports.get(REPEATED[variable])
                # 0 = the system chooses; anything in the range is reported above.
                if int(value) not in (0, want) and int(value) < LOWEST_OUTGOING:
                    findings.append(f"{name}:{n}: {variable} is {value} here and {want} in {PORTS}")
        before = line
    return findings


def _name(call: ast.Call) -> str:
    return call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id if isinstance(call.func, ast.Name) else ""


def _calls(scope: ast.AST, *names: str) -> list[ast.Call]:
    return [n for n in ast.walk(scope) if isinstance(n, ast.Call) and _name(n) in names]


def _port_zero(call: ast.Call) -> bool:
    address = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "address"), None)
    return (isinstance(address, ast.Tuple) and len(address.elts) >= 2 and isinstance(address.elts[1], ast.Constant)
            and address.elts[1].value == 0)


def _hands_over(scope: ast.AST) -> bool:
    """The port of a socket leaves this function or class."""
    if isinstance(scope, ast.ClassDef):  # its own attribute is no way out, unless the method closes the socket again
        return any(_leaves(f) for f in ast.walk(scope)
                   if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef) and _closes(f))
    return _leaves(scope)


def _closes(function: ast.AST) -> bool:
    withs = [i.context_expr for w in ast.walk(function) if isinstance(w, ast.With) for i in w.items]
    return bool(_calls(function, "close")) or any(_calls(w, "socket", "create_server") for w in withs)


def _leaves(scope: ast.AST) -> bool:
    """By return, yield, the environment or an attribute, also through a name of its own."""
    known: set[str] = set()  # names that hold the port

    def port_in(value: ast.AST | None) -> bool:
        return value is not None and (bool(_calls(value, "getsockname")) or any(
            isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in known for n in ast.walk(value)))

    sets = [n for n in ast.walk(scope) if isinstance(n, ast.Assign | ast.AnnAssign | ast.NamedExpr)]
    for _ in range(3):  # x = s.getsockname()[1]; y = str(x)
        for node in sets:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if port_in(node.value):
                known |= {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    for node in ast.walk(scope):
        if isinstance(node, ast.Return | ast.Yield | ast.YieldFrom) and port_in(node.value):
            return True
        if isinstance(node, ast.Assign | ast.AnnAssign) and port_in(node.value):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            parts = [p for t in targets for p in (t.elts if isinstance(t, ast.Tuple | ast.List) else [t])]
            if any(isinstance(p, ast.Attribute) or (isinstance(p, ast.Subscript) and "environ" in ast.dump(p.value)) for p in parts):
                return True
        if isinstance(node, ast.Call) and (_name(node) in {"putenv", "setenv", "setattr"} or (
            isinstance(node.func, ast.Attribute) and "environ" in ast.dump(node.func.value))
        ) and any(port_in(a) for a in [*node.args, *(k.value for k in node.keywords)]):
            return True
    return False


def _scopes(node: ast.AST) -> Iterator[ast.AST]:
    """The outermost classes and functions; what stands outside them is judged alone, with the whole module as its scope."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            yield child
        else:
            yield from _scopes(child)


def check_port_zero(name: str, text: str) -> list[str]:
    advice = "asks the system for a port and gives it to another process (SR-131); use infra/local/free_test_port.py"
    if not name.endswith(".py"):
        return [f"{name}:{n}: {advice}" for n, line in enumerate(text.splitlines(), 1) if PORT_ZERO.search(line)]
    if not re.search(r"\b(bind|create_server)\b", text):
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [f"{name}:{exc.lineno}: cannot be parsed, so its use of port 0 is unknown"]
    found: set[int] = set()
    for scope in (*_scopes(tree), tree):
        asks = [c for c in _calls(scope, "bind", "create_server") if _port_zero(c)]
        if scope is tree:
            inside = {id(c) for s in _scopes(tree) for c in _calls(s, "bind", "create_server")}
            asks = [c for c in asks if id(c) not in inside]
        handed_over = _hands_over(scope)
        for call in asks:
            keeps = _calls(scope, "listen" if _name(call) == "bind" else "accept")
            if not keeps or handed_over:
                found.add(call.lineno)
    return [f"{name}:{n}: {advice}" for n in sorted(found)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--range-file", type=Path, default=RANGE)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    try:
        ports, findings = check_ports_file((root / PORTS).read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"check-ports: {PORTS} cannot be read ({type(exc).__name__})", file=sys.stderr)
        return 2
    if not ports:
        print(f"check-ports: {PORTS} names no port; refusing to pass", file=sys.stderr)
        return 2
    scanned = 0
    for path in files(root):
        name = path.relative_to(root).as_posix()
        if name == PORTS or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        findings += check_file(name, text, ports) + check_port_zero(name, text)
    machine = "not Linux, range not read"
    if args.range_file.is_file():
        low, high = map(int, args.range_file.read_text(encoding="utf-8").split())
        machine = f"{low} to {high}"
        taken = sorted(p for p in ports.values() if low <= p <= high)
        if taken:
            findings.append(f"{args.range_file}:1: this machine takes {machine} for outgoing connections, and {taken} lie there")
    for f in findings:
        print(f"FINDING {f}")
    print(f"check-ports: {len(ports)} fixed port(s), {scanned} other file(s), this machine: {machine}, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
