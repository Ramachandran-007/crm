"""Self-tests of ``check_ports.py`` (SR-131): each rule must be able to fail, and the scripts must use the numbers it checks.

A port of the range for outgoing connections is written here as ``LOW + n``, so that this file does not trip the guard.
"""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.S04_SEC_19]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PORTS = "infra/local/test-ports.sh"
sys.path.append(str(REPO / "infra" / "local"))
from free_test_port import free_test_ports, random_ports  # noqa: E402  (path set just above)

LOW = 32768  # where Linux starts to take ports for outgoing connections
BAD = LOW + 25334
DEV = LOW + 22664  # the PostgreSQL port of the developer's own stack
SQLSTATE = LOW + 7233
RANGE = f"{LOW}\t60999\n"


def _check(root: Path, machine: str = RANGE) -> tuple[int, str]:
    (root / "range").write_text(machine, encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(HERE / "check_ports.py"), "--root", str(root), "--range-file", str(root / "range")],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "infra/local").mkdir(parents=True)
    shutil.copy(REPO / PORTS, tmp_path / PORTS)
    return tmp_path


def _write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def _values() -> dict[str, int]:
    return {k: int(v) for k, v in re.findall(r"(?m)^([A-Z0-9_]+_PORT)=(\d+)", (REPO / PORTS).read_text(encoding="utf-8"))}


def test_the_ports_file_alone_passes(tree: Path) -> None:
    code, out = _check(tree)
    assert code == 0 and "12 fixed port(s)" in out and "0 finding(s)" in out, out


@pytest.mark.parametrize(
    "old,new,why",
    [
        ("FI_FAULTY_PORT=28102", f"FI_FAULTY_PORT={BAD}", "not in 25000 to 29999"),
        ("FI_FAULTY_PORT=28102", f"FI_FAULTY_PORT={LOW}", "not in 25000 to 29999"),
        ("FI_FAULTY_PORT=28102", "FI_FAULTY_PORT=28101", "FI_API_PORT has the same port"),
        ("GATE_API_PORT=28100", "GATE_API_PORT=27017", "known for another service"),
        ("RANDOM_PORTS=(20000 24999)", f"RANDOM_PORTS=(20000 {LOW})", "the block for random ports"),
        ("RANDOM_PORTS=(20000 24999)", "RANDOM_PORTS=(20000 25500)", "the block for random ports"),
    ],
    ids=["in-the-range", "first-of-the-range", "used-twice", "common-service", "random-in-the-range", "random-over-fixed"],
)
def test_a_wrong_number_in_the_ports_file_fails(tree: Path, old: str, new: str, why: str) -> None:
    text = (tree / PORTS).read_text(encoding="utf-8")
    assert text.count(old) == 1, "the ports file has changed: update this case"
    (tree / PORTS).write_text(text.replace(old, new), encoding="utf-8")
    code, out = _check(tree)
    assert code == 1 and f"FINDING {PORTS}:" in out and why in out, out


@pytest.mark.parametrize(
    "name,text",
    [
        ("Makefile", "up:\n\tserve --listen {bad}\n"),
        (".github/workflows/ci.yml", "env:\n  WHERE: '{bad}'\n"),
        ("infra/local/x.sh", 'API="${{SOME_NAME:-{bad}}}"\n'),
        ("infra/local/docker-compose.x.yml", '    ports:\n      - "127.0.0.1:${{X:-{bad}}}:5432"\n'),
        ("infra/local/.env.example", "SOME_PORT={bad}\n"),
        ("infra/local/README.md", "It listens on {bad}.\n"),
        ("tests/fixtures/x.sh", "reserved=(8000 {bad})\n"),
        ("tests/security/test_x.py", 'URL = "http://127.0.0.1:{bad}"\n'),
        ("tests/ci/test_x.py", 'OK = ["--pg-port", "{bad}"]\n'),
        ("tests/ci/test_x.py", "PORTS = [\n    {bad},\n]\n"),
        ("tests/perf/x.py", "api_port = {bad}\n"),
        ("apps/api/tests/test_x.py", "PORT = {bad}\n"),
        ("packages/a/tests/test_x.py", 'ADDRESS = "localhost:{bad}"\n'),
        ("apps/api/src/a/config.py", "DEFAULT_PORT = {bad}\n"),
    ],
)
def test_a_fixed_port_of_the_range_fails_wherever_it_stands(tree: Path, name: str, text: str) -> None:
    _write(tree, name, text.format(bad=BAD))
    code, out = _check(tree)
    line = 1 + text.format(bad="@").split("@")[0].count("\n")
    assert code == 1 and f"FINDING {name}:{line}: port {BAD}" in out and "1 finding(s)" in out, out


@pytest.mark.parametrize("number", [DEV, SQLSTATE], ids=["developers-port", "sqlstate"])
@pytest.mark.parametrize(
    "name,text",
    [
        ("tests/fixtures/fi/docker-compose.fi.yml", '    ports:\n      - "127.0.0.1:{n}:5432"\n'),  # the reviewer's probe
        ("tests/fixtures/fi/docker-compose.fi.yml", "    ports:\n      - {n}:5432\n"),
        ("infra/local/docker-compose.gate.yml", '    ports:\n      - "127.0.0.1:${{X:-{n}}}:5432"\n'),
        ("tests/fixtures/fi/docker-compose.fi.yml", '    ports:\n      - target: 5432\n        published: "{n}"\n'),
        ("tests/fixtures/x.sh", 'PG_PORT="${{REVENUEOS_X:-{n}}}"\n'), ("tests/fixtures/x.sh", "export SOME_PG_PORT={n}\n"),
        ("Makefile", "up:\n\tserve --pg-port {n}\n"), (".github/workflows/ci.yml", "env:\n  SOME_PORT: '{n}'\n"),
        ("tests/security/test_x.py", "pg_port = {n}\n"), ("apps/a/tests/kit.py", "class S:\n    port: int = {n}\n"),
        ("tests/perf/x.py", 'OPTIONS = ["--port", "{n}"]\n'), ("packages/a/tests/test_x.py", 'GIVE = {{"port": {n}}}\n'),
    ],
)
def test_no_test_stack_gets_a_port_that_may_only_be_named(tree: Path, name: str, text: str, number: int) -> None:
    """SR-141 (a): the ports of the developer's stack and SQLSTATE codes are left alone only where nothing gets them."""
    _write(tree, name, text.format(n=number))
    code, out = _check(tree)
    line = 1 + text.format(n="@").split("@")[0].count("\n")
    assert code == 1 and f"FINDING {name}:{line}: port {number}" in out and "1 finding(s)" in out, out


def test_the_developers_stack_gets_no_sqlstate_either(tree: Path) -> None:
    _write(tree, "infra/local/docker-compose.yml", f'    ports:\n      - "127.0.0.1:{SQLSTATE}:5432"\n')
    code, out = _check(tree)
    assert code == 1 and f"docker-compose.yml:2: port {SQLSTATE}" in out, out


def test_what_the_check_does_not_see_is_written_down(tree: Path) -> None:
    """SR-141 (c). If this fails because the check has become better, take the sentence out of its docstring."""
    _write(tree, "tests/security/test_x.py", f"SERVER = {BAD}\n")
    assert _check(tree)[0] == 0 and "a bare number in a test module" in (HERE / "check_ports.py").read_text(encoding="utf-8")


def test_the_owners_ports_other_numbers_and_the_env_file_are_left_alone(tree: Path) -> None:
    _write(tree, "infra/local/docker-compose.yml", f'  - "127.0.0.1:${{POSTGRES_HOST_PORT:-{DEV}}}:5432"\n  - "127.0.0.1:{LOW + 24465}:7233"\n')
    _write(tree, "infra/local/.env.example", f"POSTGRES_HOST_PORT={DEV}\n")
    _write(tree, "tests/fixtures/x.sh", "# never the dev port 55432\nreserved=(8000 55432)\n")
    _write(tree, "tests/fixtures/y.sql", "-- the port of it: 42501 is refused, 40001: try again\n")
    _write(tree, "tests/security/test_x.py", 'DENIED = "42501"\nBODY = b" " * 65536\nassert 1024 <= port <= 65535\nX = "ab55999cd"\n')
    _write(tree, "infra/local/.env", f"SECRET_PORT={BAD}\n")  # the owner's file: never opened
    (tree / "infra/local/.env").chmod(0)
    code, out = _check(tree)
    assert code == 0 and "0 finding(s)" in out, out


@pytest.mark.parametrize("text", ["REVENUEOS_GATE_PG_PORT=25999\n", 'p="${REVENUEOS_GATE_PG_PORT:-25999}"\n'], ids=["value", "default"])
def test_a_second_place_with_another_number_fails(tree: Path, text: str) -> None:
    _write(tree, "infra/local/.env.example", text)
    code, out = _check(tree)
    assert code == 1 and "REVENUEOS_GATE_PG_PORT is 25999 here and 25433 in" in out, out


def test_a_machine_that_gives_out_these_ports_fails(tree: Path) -> None:
    code, out = _check(tree, "15000\t60999\n")
    assert code == 1 and "this machine takes 15000 to 60999 for outgoing connections" in out, out
    code, out = _check(tree)
    assert code == 0 and f"this machine: {LOW} to 60999" in out, out


def test_no_ports_file_is_no_pass(tmp_path: Path) -> None:
    code, out = _check(tmp_path)
    assert code == 2 and PORTS in out, out
    _write(tmp_path, PORTS, "# empty\n")
    assert _check(tmp_path)[0] == 2


def test_the_repository_passes() -> None:
    r = subprocess.run([sys.executable, "-I", str(HERE / "check_ports.py")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


# ---- the scripts really use that file ------------------------------------------------------------------------------
def _wrapper(tmp_path: Path, gate_line: str) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / "x.env"
    text = (REPO / "infra/local/.env.example").read_text(encoding="utf-8")
    env_file.write_text(re.sub(r"(?m)^REVENUEOS_GATE_PG_PORT=.*\n", gate_line, text), encoding="utf-8")
    return subprocess.run(["bash", str(REPO / "infra/local/run-with-env.sh"), "--stack", "gate", "printenv", "REVENUEOS_PG_HOST_PORT"],
                          env={"PATH": "/usr/bin:/bin", "REVENUEOS_COMPOSE_ENV_FILE": str(env_file)}, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("given,want", [(None, "gate"), ("old", "gate"), ("25999", "25999")], ids=["unset", "old-default", "own-choice"])
def test_the_gate_stack_leaves_the_old_default_port_behind(tmp_path: Path, given: str | None, want: str) -> None:
    """An ``.env`` copied before SR-131 names the old port. Its owner does not have to change it."""
    values = _values()
    number = str(values["OLD_GATE_PG_PORT"]) if given == "old" else given
    r = _wrapper(tmp_path, f"REVENUEOS_GATE_PG_PORT={number}\n" if number else "")
    assert (r.returncode, r.stdout.strip()) == (0, str(values["GATE_PG_PORT"]) if want == "gate" else want), r.stderr


def test_a_random_port_is_below_the_range_free_and_not_reserved() -> None:
    assert (random_ports().start, random_ports().stop) == (20000, 25000)
    script = f'cd /; . "{REPO / PORTS}"; for _ in 1 2 3 4 5 6 7 8; do free_test_port 20000 20001; done'
    r = subprocess.run(["bash", "-euc", script], capture_output=True, text=True, timeout=60)
    drawn = [int(p) for p in r.stdout.split()] + free_test_ports(50)
    assert r.returncode == 0 and len(drawn) == 58 and all(p in random_ports() for p in drawn), r.stdout + r.stderr
    assert len(set(drawn[8:])) == 50, "the ports of one call must differ"


def _two_neighbours() -> int:
    return next(p for p in random_ports() if p % 2 == 0 and _is_free(p) and _is_free(p + 1))


def _is_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


@pytest.mark.parametrize("holder", ["outgoing-connection", "listener"])
def test_a_port_in_use_is_replaced_by_another(holder: str) -> None:
    """``bind`` sees both; a connect would take the port that an outgoing connection holds for a free one."""
    first = _two_neighbours()
    with socket.create_server(("127.0.0.1", 0)) as server, socket.socket() as held:
        held.bind(("127.0.0.1", first))
        if holder == "listener":
            held.listen()
        else:
            held.connect(server.getsockname())
            server.accept()[0].close()
        for _ in range(20):
            assert free_test_ports(1, among=range(first, first + 2)) == [first + 1]
        with pytest.raises(RuntimeError, match="fewer than 1 free"):
            free_test_ports(1, taken={first + 1}, among=range(first, first + 2))
        with pytest.raises(RuntimeError, match="fewer than 2 free"):
            free_test_ports(2, among=range(first, first + 2))


def test_the_shell_function_fails_when_no_port_is_left() -> None:
    everything = " ".join(str(p) for p in random_ports())
    r = subprocess.run(["bash", "-uc", f'. "{REPO / PORTS}"; free_test_port {everything}'], capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and r.stdout == "" and "fewer than 1 free" in r.stderr, r.stdout + r.stderr


# ---- port 0: never for another process -----------------------------------------------------------------------------
HANDED_OVER = {
    "with": "def free_port():\n    with socket.socket() as s:\n        s.bind(('127.0.0.1', 0))\n        return s.getsockname()[1]\n",
    "in-a-class": "class Stack:\n    def __init__(self):\n        with socket.socket() as s:\n            s.bind(('', 0))\n            self.port = s.getsockname()[1]\n",
    "several": "def ports(n):\n    held = [socket.create_server(('127.0.0.1', 0)) for _ in range(n)]\n    out = [s.getsockname()[1] for s in held]\n    return out\n",
    "listens-and-returns-it": "def port():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 0))\n    s.listen()\n    return int(s.getsockname()[1])\n",
    "ipv6": "def port():\n    s = socket.socket(socket.AF_INET6)\n    s.bind(('::1', 0, 0, 0))\n    PORTS.append(s.getsockname()[1])\n",
    "module": "s = socket.socket()\ns.bind(('127.0.0.1', 0))\nPORT = s.getsockname()[1]\n\ndef other():\n    pass\n",
    # SR-141 (b): the socket listens in all of these, so only the way out of the port shows it.
    **{f"listens-and-{how}": f"def port():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 0))\n    s.listen()\n    {line}\n" for how, line in {
        "yields": "yield s.getsockname()[1]", "yields-a-name": "p = s.getsockname()[1]\n    text = str(p)\n    yield text",
        "returns-a-name": "_, p = s.getsockname()\n    return p", "environment": "os.environ['X_PORT'] = str(s.getsockname()[1])",
        "imported-environment": "p = s.getsockname()[1]\n    environ['X'] = f'127.0.0.1:{p}'", "environment-update": "os.environ.update(X=str(s.getsockname()[1]))",
        "environment-default": "os.environ.setdefault('X', str(s.getsockname()[1]))", "monkeypatch": "monkeypatch.setenv('X', str(s.getsockname()[1]))",
        "putenv": "os.putenv('X', str(s.getsockname()[1]))", "attribute": "stack.port = s.getsockname()[1]",
        "one-of-two-attributes": "stack.port, stack.up = s.getsockname()[1], True", "setattr": "setattr(stack, 'port', s.getsockname()[1])"}.items()},
    "class-closes-it": "class Stack:\n    def __init__(self):\n        s = socket.create_server(('127.0.0.1', 0))\n        self.port = s.getsockname()[1]\n"
                       "        s.close()\n    def run(self):\n        self.s.accept()\n",
    "class-closes-it-with": "class Stack:\n    def pick(self):\n        with socket.create_server(('127.0.0.1', 0)) as s:\n            os.environ['X'] = str(s.getsockname()[1])\n"
                            "    def run(self):\n        self.s.accept()\n",
    "keyword": "def port():\n    s = socket.create_server(address=('127.0.0.1', 0))\n    x = s.getsockname()[1]\n    s.close()\n    go(x)\n",
}
KEPT = {
    "sink": "class Sink:\n    def __init__(self):\n        self.s = socket.socket()\n        self.s.bind(('127.0.0.1', 0))\n        self.s.listen(8)\n"
            "    @property\n    def port(self):\n        return self.s.getsockname()[1]\n",
    "server": "class Fake:\n    def __init__(self):\n        self.s = socket.create_server(('127.0.0.1', 0))\n    def run(self):\n        self.s.accept()\n",
    "listener-in-a-test": "def test_x():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 0))\n    s.listen()\n    call(s.getsockname()[1])\n    s.close()\n",
    "sink-with-an-attribute": "class Sink:\n    def __init__(self):\n        self.s = socket.create_server(('127.0.0.1', 0))\n        self.port = self.s.getsockname()[1]\n"
                              "    def run(self):\n        self.s.accept()\n    def stop(self):\n        self.s.close()\n",
    "own-port-in-a-test": "def test_x():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 0))\n    s.listen()\n    port = s.getsockname()[1]\n    env = {'X': str(port)}\n    run(env)\n",
    "a-chosen-port": "def is_free(port):\n    with socket.socket() as s:\n        s.bind(('127.0.0.1', port))\n",
    "not-a-socket": "def f():\n    config = Config(host='127.0.0.1', port=0)\n    x.bind(engine)\n",
}


@pytest.mark.parametrize("where", ["apps/a/tests/kit.py", "packages/a/tests/kit.py", "tests/perf/kit.py", "infra/local/kit.py"])
@pytest.mark.parametrize("case", HANDED_OVER)
def test_a_port_from_the_system_for_another_process_fails(tree: Path, case: str, where: str) -> None:
    _write(tree, where, "import socket\n" + HANDED_OVER[case])
    code, out = _check(tree)
    assert code == 1 and f"FINDING {where}:" in out and "use infra/local/free_test_port.py" in out and "1 finding(s)" in out, out


@pytest.mark.parametrize("case", KEPT)
def test_a_program_may_listen_on_its_own_port_zero(tree: Path, case: str) -> None:
    _write(tree, "tests/kit.py", "import socket\n" + KEPT[case])
    code, out = _check(tree)
    assert code == 0 and "0 finding(s)" in out, out


@pytest.mark.parametrize("name,text", [
    ("tests/fixtures/x.sh", """p="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"\n"""),
    ("tests/x.py", "def f(:\n    s.bind(('127.0.0.1', 0))\n"),
], ids=["shell", "unreadable-python"])
def test_a_port_from_the_system_in_a_script_or_unreadable_file_fails(tree: Path, name: str, text: str) -> None:
    _write(tree, name, text)
    code, out = _check(tree)
    assert code == 1 and f"FINDING {name}:1: " in out and "1 finding(s)" in out, out


def test_an_outgoing_connection_takes_a_port_that_looked_free() -> None:
    """The cause of SR-131: whoever connects to the port is told that nobody listens, and yet it cannot be used."""
    with socket.create_server(("127.0.0.1", 0)) as server, socket.create_connection(server.getsockname()) as outgoing:
        accepted, (_, port) = server.accept()
        assert port == outgoing.getsockname()[1]
        with socket.socket() as probe, socket.socket() as wanted:
            assert probe.connect_ex(("127.0.0.1", port)) != 0
            wanted.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError, match="in use"):
                wanted.bind(("127.0.0.1", port))
        accepted.close()
