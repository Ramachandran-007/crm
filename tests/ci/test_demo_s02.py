"""The S02 demo script when things go wrong around it (SR-114): kill -9, a stack left behind, Docker not usable.

The real ``infra/local/demo-s02.sh`` runs from a temporary folder with a stand-in ``docker`` that only keeps notes. No
container is started here, and the repository's own ``build/demo-s02`` is not touched. ``test_demo_s03.py`` and ``test_demo_s04.py`` run
the same cases on the demos of S03 and S04.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

REPO = Path(__file__).resolve().parents[2]
sys.path.append(str(REPO / "infra" / "local"))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)

NEEDED = (
    *(f".venv/bin/{n}" for n in (
        "python", "revenueos-migrate", "revenueos-seed", "revenueos-api", "revenueos-dev-token", "revenueos-relay",
        "revenueos-workflow-worker", "revenueos-activity-worker", "revenueos-agent-worker", "revenueos-monitor")),
    "tests/fixtures/create_inspector_role.sh", "tests/fixtures/qa_gate_env.sh", "infra/local/s02-operator.sh",
    "infra/local/s03-operator.sh", "infra/local/s04-operator.sh",
)
# state/: containers and networks (the ids that exist), inspect.ID (folder|address:port|), info-error, log, and
# hangs-at (the service whose start never ends; a service before it starts, all others fail)
FAKE_DOCKER = """#!/usr/bin/env bash
cd "$(dirname "$0")/../state"
echo "$*" >>log
case "$*" in
  info*) [[ ! -f info-error ]] || { cat info-error >&2; exit 1; } ;;
  ps*) cat containers ;;
  "network ls"*) cat networks ;;
  inspect*) cat "inspect.${!#}" ;;
  compose*" up "*)
    echo "c-${!#}" >>containers; echo n1 >networks
    [[ -f hangs-at ]] || exit 1
    [[ "$(cat hangs-at)" == "${!#}" ]] || exit 0
    echo $$ >up-pid; sleep 300; exit 1 ;;
  compose*" down "*) : >containers; : >networks ;;
esac
"""
# The hour in India is noon unless a test says otherwise: the demo of S04 does not start shortly before midnight there.
FAKE_DATE = """#!/usr/bin/env bash
if [[ "$*" == +%H%M && "$TZ" == Asia/Kolkata ]]; then echo "${QA_INDIA:-1200}"; else exec /usr/bin/date "$@"; fi
"""


@pytest.fixture
def demo() -> str:
    return "demo-s02"


@pytest.fixture
def folder(tmp_path: Path, demo: str) -> Path:
    for name, body in {**dict.fromkeys(NEEDED, "#!/bin/sh\nexit 1\n"), "bin/docker": FAKE_DOCKER, "bin/date": FAKE_DATE}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(body, encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    for name in (f"{demo}.sh", "test-ports.sh", "free_test_port.py"):
        shutil.copy(REPO / "infra/local" / name, tmp_path / "infra/local")
    (tmp_path / "state").mkdir()
    for name in ("containers", "networks", "log"):
        (tmp_path / "state" / name).touch()
    (tmp_path / "build" / demo).mkdir(parents=True)
    return tmp_path


def _build(folder: Path) -> Path:
    path, = (folder / "build").iterdir()  # its name is the name of the demo
    return path


def _start(folder: Path, **env: str) -> subprocess.Popen[str]:
    full = {"PATH": f"{folder / 'bin'}:{os.environ['PATH']}", "HOME": str(folder), **env}
    return subprocess.Popen(["bash", str(folder / "infra/local" / f"{_build(folder).name}.sh")], env=full, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def _run(folder: Path, **env: str) -> tuple[int, str]:
    process = _start(folder, **env)
    out, _ = process.communicate(timeout=60)
    return process.returncode, out


def _free_ports() -> tuple[str, str]:
    first, second = free_test_ports(2)
    return str(first), str(second)


def _leave_behind(folder: Path, *, inspect: str = "", note: str = "1-1.0 {port} 1", container: bool = True, temporal: str = "") -> None:
    """What an earlier run left: a network, its containers as docker describes them (``temporal``: a second one), and its note."""
    port, second = _free_ports()
    (folder / "state" / "networks").write_text("n1\n", encoding="utf-8")
    containers = {"c-postgres": inspect or OURS} | ({"c-temporal": temporal} if temporal else {})
    for name, text in containers.items() if container else ():
        with (folder / "state" / "containers").open("a", encoding="utf-8") as f:
            f.write(name + "\n")
        (folder / "state" / f"inspect.{name}").write_text(text.format(folder=folder, port=port, second=second) + "\n", encoding="utf-8")
    if note:
        (_build(folder) / "started").write_text(note.format(port=port, second=second) + "\n", encoding="utf-8")


OURS = "{folder}/infra/local|127.0.0.1:{port}|"
OURS_TEMPORAL = "{folder}/infra/local|127.0.0.1:{second}|"
BOTH_PORTS = "1-1.0 {port} 1 {second}"  # the note since the demo has a Temporal of its own (S03)


@pytest.mark.parametrize("service,containers", [("postgres", ["c-postgres"]), ("temporal", ["c-postgres", "c-temporal"])])
def test_kill_9_of_the_outer_process_stops_the_demo_and_removes_its_stack(folder: Path, service: str, containers: list[str]) -> None:
    state, art = folder / "state", _build(folder)
    (state / "hangs-at").write_text(service, encoding="utf-8")
    process = _start(folder)
    deadline = time.monotonic() + 30
    while not (state / "up-pid").is_file() or not (state / "up-pid").read_text():
        assert time.monotonic() < deadline and process.poll() is None, "the demo did not reach the start of its stack"
        time.sleep(0.05)
    assert (art / "stack.env").is_file() and (state / "containers").read_text().split() == containers
    ports = dict(line.split("=", 1) for line in (art / "stack.env").read_text().splitlines() if "_PORT=" in line)
    _, pg_port, _, temporal_port = (art / "started").read_text().split()
    assert pg_port != temporal_port and {pg_port, temporal_port} <= set(ports.values()), "the note names the ports of the stack"
    process.send_signal(signal.SIGKILL)
    out, _ = process.communicate(timeout=60)  # the output ends only when the guard has ended too
    assert process.returncode == -signal.SIGKILL
    assert out.rstrip().endswith("DEMO RESULT: FAIL (killed before the end)"), out
    assert "Nothing of this demo is left running" in out and "PASS" not in out, out
    assert not (art / "stack.env").exists() and not (art / "started").exists()
    assert (state / "containers").read_text() == (state / "networks").read_text() == ""
    assert not Path(f"/proc/{(state / 'up-pid').read_text().strip()}").exists()


@pytest.mark.parametrize(
    "left",
    [{}, {"temporal": OURS_TEMPORAL, "note": BOTH_PORTS}, {"inspect": OURS_TEMPORAL, "note": BOTH_PORTS}],
    ids=["postgres", "both-containers", "temporal-only"],
)
def test_the_next_start_removes_what_is_provably_its_own_and_says_so(folder: Path, left: dict) -> None:
    _leave_behind(folder, **left)
    code, out = _run(folder)
    log = (folder / "state" / "log").read_text(encoding="utf-8")
    assert f"An earlier demo from this folder was cut off. Removing what it left: project revenueos-{_build(folder).name}" in out, out
    assert 0 < log.index(" down ") < log.index(" up "), log
    assert code == 1 and "[FAILED] blank PostgreSQL started" in out, out  # the stand-in cannot start one


@pytest.mark.parametrize(
    "left",
    [
        {"note": ""},
        {"inspect": "/another/copy/infra/local|127.0.0.1:{port}|"},
        {"inspect": "{folder}/infra/local|127.0.0.1:1|"},
        {"container": False},
        {"note": BOTH_PORTS, "temporal": "{folder}/infra/local|127.0.0.1:1|"},
        {"note": BOTH_PORTS, "temporal": "/another/copy/infra/local|127.0.0.1:{second}|"},
        {"note": BOTH_PORTS, "temporal": "{folder}/infra/local|0.0.0.0:{second}|"},
        {"note": BOTH_PORTS, "temporal": "{folder}/infra/local|127.0.0.1:{second}|127.0.0.1:{port}|"},
        {"note": BOTH_PORTS, "temporal": "{folder}/infra/local|"},
        {"note": "1-1.0 {port} 1 1", "temporal": OURS_TEMPORAL},
        {"note": "1-1.0 {port} 1", "temporal": OURS_TEMPORAL},
        {"note": "1-1.0 {port} 1 x{second}", "temporal": OURS_TEMPORAL},
        {"note": "1-1.0 1 1 {second}", "temporal": OURS_TEMPORAL},
    ],
    ids=["no-note", "another-folder", "another-port", "network-only", "temporal-on-another-port", "temporal-of-another-folder",
         "temporal-on-every-address", "temporal-with-two-ports", "temporal-without-a-port", "note-with-another-temporal-port", "note-without-a-temporal-port", "note-with-a-broken-temporal-port",
         "note-with-another-postgres-port"],
)
def test_the_next_start_leaves_a_stack_alone_that_may_be_someone_elses(folder: Path, left: dict) -> None:
    _leave_behind(folder, **left)
    code, out = _run(folder)
    assert code == 2 and "nothing proves that this copy of the repository started it" in out, out
    log = (folder / "state" / "log").read_text(encoding="utf-8")
    assert " down " not in log and " up " not in log, log


NO_PERMISSION = "permission denied while trying to connect to the docker API at unix:///var/run/docker.sock"
NOT_REACHABLE = "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"


@pytest.mark.parametrize(
    "error,what,todo",
    [
        (NO_PERMISSION, "this terminal has no permission to use Docker", "sudo usermod -aG docker"),
        ("dial unix /var/run/docker.sock: connect: permission denied", "this terminal has no permission to use Docker",
         "sudo usermod -aG docker"),
        (NOT_REACHABLE, "docker daemon not reachable", "start Docker"),
    ],
    ids=["no-permission", "no-permission-other-wording", "not-reachable"],
)
def test_docker_not_usable_names_the_case_and_what_to_do(folder: Path, error: str, what: str, todo: str) -> None:
    (folder / "state" / "info-error").write_text(error + "\n", encoding="utf-8")
    code, out = _run(folder)
    lines = out.splitlines()
    assert code == 2 and len(lines) == 3 and lines[0] == f"demo: prerequisite missing: {what}", out
    assert lines[1].startswith("  What to do: ") and todo in lines[1], out
    assert lines[2].startswith("  Docker's own message is not shown here") and "docker info" in lines[2], out


# Made-up settings, put together here so that no address with a password stands in this file.
@pytest.mark.parametrize(
    "var,userinfo,rest,said",
    [
        ("http_proxy", "carol:topsecret", "proxy.example/", "http://carol:topsecret{at}proxy.example refused"),
        ("HTTPS_PROXY", "bob:pa%40ss", "proxy.example:3128", "user bob:pa%40ss, decoded pa@ss, refused"),
        ("DOCKER_HOST", "dave:Sekr3t", "box.example", "wrong login Sekr3t"),
    ],
    ids=["value-ends-in-slash", "encoded-and-decoded", "bare-password"],
)
def test_sr125_nothing_of_dockers_own_text_is_printed(
    folder: Path, var: str, userinfo: str, rest: str, said: str
) -> None:
    """SR-125: Docker's error can repeat a login from the caller's settings, in any form. So none of it is shown."""
    (folder / "state" / "info-error").write_text(f"{said.format(at='@')}\n{NOT_REACHABLE}\n", encoding="utf-8")
    code, out = _run(folder, **{var: f"http://{userinfo}@{rest}"})
    assert code == 2 and "docker daemon not reachable" in out, out
    for secret in (*userinfo.split(":"), "pa@ss", rest.rstrip("/"), "refused", "wrong login", "docker.sock"):
        assert secret not in out, out
