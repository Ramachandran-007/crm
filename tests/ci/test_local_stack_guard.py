"""Two copies of the repository, one local stack: nothing here changes the stack of another folder or its databases (SR-150).

Both copies have the project name revenueos-local. Without the check ``make up`` in the second copy replaces the containers of the
first, and ``make down`` removes them. Here the real script, and the real targets of the Makefile, run in a small copy of the
repository with a stand-in for docker: it says to which folder each container belongs, and writes down every other call.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import signal
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

REPO = Path(__file__).resolve().parents[2]
LOCAL = Path("infra/local")
DOCKER = """#!/usr/bin/env bash
case "$*" in
  "compose version") exit 0 ;;
  "ps -a --filter label=com.docker.compose.project=revenueos-local --format "*working_dir*)
    [[ -f "$STUB/folders" ]] || { echo "Cannot connect to the Docker daemon" >&2; exit 1; }
    cat "$STUB/folders" ;;
  *) echo "$*" >>"$STUB/calls" ;;
esac
"""
CHANGES = [("up", "-d", "--wait", "postgres"), ("down",), ("--profile", "workflow", "--profile", "workflow-ui", "down"), ("--profile=workflow", "up"),
           ("stop",), ("start",), ("restart", "postgres"), ("rm", "-f"), ("kill",), ("create",), ("run", "postgres", "ps"), ("pull",),
           ("--project-name", "x", "ps"), ("a-new-one",), ()]
READS = [("ps", "-q", "postgres"), ("--profile", "workflow", "ps"), ("exec", "-T", "postgres", "date"), ("logs", "postgres"), ("port", "temporal", "7233")]


class Copy:
    def __init__(self, tmp: Path) -> None:
        self.root, self.stub = tmp / "this copy", tmp / "stub"
        self.here = self.root / LOCAL
        self.here.mkdir(parents=True)
        for name in ("run-with-env.sh", "stack-folder.sh", "s02-operator.sh", "rotate-local-passwords.sh", "rotate_local_passwords.py",
                     "test-ports.sh", "docker-compose.yml", "docker-compose.gate.yml"):
            shutil.copy(REPO / LOCAL / name, self.here / name)
        shutil.copy(REPO / LOCAL / ".env.example", self.here / ".env")
        shutil.copy(REPO / "Makefile", self.root / "Makefile")
        self.stub.mkdir()
        (self.stub / "docker").write_text(DOCKER, encoding="utf-8")
        (self.stub / "docker").chmod(0o755)
        self.other = tmp / "the first copy" / LOCAL
        self.other.mkdir(parents=True)

    def containers_of(self, *folders: object) -> None:
        (self.stub / "folders").write_text("".join(f"{f}|\n" for f in folders), encoding="utf-8")

    def run(self, *command: object, cwd: Path | None = None, **extra: str) -> tuple[int, str, list[str]]:
        env = {"PATH": f"{self.stub}:{os.environ['PATH']}", "HOME": str(self.stub), "STUB": str(self.stub)} | extra
        process = subprocess.Popen([str(c) for c in command], cwd=cwd or self.root, env=env, text=True, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            out, _ = process.communicate(timeout=60)
        except BaseException:  # the children of make too, not only make
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
        calls = self.stub / "calls"
        return process.returncode, out, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []

    def compose(self, *args: str, stack: str = "local", **extra: str) -> tuple[int, str, list[str]]:
        return self.run(self.here / "run-with-env.sh", "--stack", stack, "compose", *args, **extra)


@pytest.fixture
def copy(tmp_path: Path) -> Copy:
    return Copy(tmp_path)


def _refused(result: tuple[int, str, list[str]], copy: Copy) -> str:
    code, out, calls = result
    assert code == 2 and not calls, (out, calls)
    [line] = out.splitlines()
    assert "refused, nothing was changed" in line and str(copy.here) in line
    return line


@pytest.mark.parametrize("args", CHANGES, ids=" ".join)
def test_the_stack_of_another_folder_is_not_changed(copy: Copy, args: tuple[str, ...]) -> None:
    copy.containers_of(copy.other)
    line = _refused(copy.compose(*args), copy)
    assert f"belongs to the folder {copy.other}," in line and "'make down' there first" in line and "REVENUEOS_REPLACE_STACK_OF=" in line


@pytest.mark.parametrize("args", READS, ids=" ".join)
def test_reading_is_not_refused(copy: Copy, args: tuple[str, ...]) -> None:
    copy.containers_of(copy.other)
    code, out, calls = copy.compose(*args)
    assert code == 0 and len(calls) == 1 and calls[0].endswith(" ".join(args)), out


@pytest.mark.parametrize("args", CHANGES, ids=" ".join)
@pytest.mark.parametrize("folders", ["none", "this one", "this one by a link"])
def test_no_container_or_the_same_folder_goes_through(copy: Copy, args: tuple[str, ...], folders: str) -> None:
    link = copy.stub / "link"
    link.symlink_to(copy.root)
    copy.containers_of(*{"none": [], "this one": [copy.here] * 2, "this one by a link": [link / LOCAL]}[folders])
    code, out, calls = copy.compose(*args)
    assert code == 0 and len(calls) == 1 and calls[0].endswith(" ".join(("--env-file", "infra/local/.env", *args))), out


def test_the_same_folder_by_a_link_is_no_other_folder(copy: Copy) -> None:
    (copy.stub / "link").symlink_to(copy.root)
    copy.containers_of(copy.here)
    code, out, calls = copy.run(copy.stub / "link" / LOCAL / "run-with-env.sh", "compose", "up")
    assert code == 0 and len(calls) == 1, out


def test_one_container_of_another_folder_is_enough(copy: Copy) -> None:
    copy.containers_of(copy.here, copy.other)
    _refused(copy.compose("up"), copy)


def test_the_message_for_a_folder_that_is_gone(copy: Copy) -> None:
    gone = copy.stub / "gone" / LOCAL
    copy.containers_of(gone)
    line = _refused(copy.compose("up"), copy)
    assert str(gone) in line and "that folder is gone" in line and "make down" not in line


def test_the_words_of_the_message_let_exactly_this_command_through(copy: Copy) -> None:
    """As a person would: the variable is copied from the message, with the quoting of a folder that has blanks in its name."""
    copy.containers_of(copy.other)
    line = _refused(copy.compose("up"), copy)
    setting = line.split("put ", 1)[1].split(" in front of", 1)[0]
    code, out, calls = copy.run("bash", "-c", f"{setting} infra/local/run-with-env.sh compose down")
    assert code == 0 and len(calls) == 1 and calls[0].endswith(" down"), out


@pytest.mark.parametrize("value", ["", "yes", "1", "infra/local", "{here}", "{other}/", "{other}x"])
def test_the_variable_must_name_the_other_folder(copy: Copy, value: str) -> None:
    copy.containers_of(copy.other)
    _refused(copy.compose("up", REVENUEOS_REPLACE_STACK_OF=value.format(here=copy.here, other=copy.other)), copy)


def test_the_variable_for_one_folder_does_not_give_up_a_third(copy: Copy) -> None:
    third = copy.stub / LOCAL
    copy.containers_of(copy.other, third)
    assert str(third) in _refused(copy.compose("up", REVENUEOS_REPLACE_STACK_OF=str(copy.other)), copy)


def test_the_variable_does_not_come_from_the_env_file(copy: Copy) -> None:
    copy.containers_of(copy.other)
    with (copy.here / ".env").open("a", encoding="utf-8") as f:
        f.write(f"\nREVENUEOS_REPLACE_STACK_OF={copy.other}\n")
    _refused(copy.compose("up"), copy)


def test_no_answer_from_docker_or_a_container_without_a_folder_is_a_refusal(copy: Copy) -> None:
    code, out, calls = copy.compose("up")
    assert code == 2 and not calls and "refused, nothing was changed: docker does not say" in out
    copy.containers_of("")
    assert "does not say which folder" in _refused(copy.compose("up"), copy)


def test_the_gate_stack_is_not_asked(copy: Copy) -> None:
    code, out, calls = copy.compose("down", stack="gate")  # there is no answer about folders here, and none is needed
    assert code == 0 and len(calls) == 1, out


@pytest.mark.parametrize("target", [("up",), ("up", "PROFILE=workflow"), ("up", "PROFILE=workflow-ui"), ("down",)], ids=" ".join)
def test_make_refuses_before_it_changes_anything(copy: Copy, target: tuple[str, ...]) -> None:
    copy.containers_of(copy.other)
    code, out, calls = copy.run("make", *target)
    assert code != 0 and not calls and f"belongs to the folder {copy.other}," in out, (out, calls)
    assert not (copy.root / "build").exists()


@pytest.mark.parametrize(("folders", "code"), [("other", 2), ("this one", 0), ("none", 0), ("no answer", 2)])
def test_check_folder_only_answers(copy: Copy, folders: str, code: int) -> None:
    if folders != "no answer":
        copy.containers_of(*{"other": [copy.other], "this one": [copy.here], "none": []}[folders])
    got, out, calls = copy.run(copy.here / "run-with-env.sh", "--stack", "local", "check-folder")
    assert (got, calls) == (code, []) and ("refused, nothing was changed" in out) == (code == 2) == bool(out), out
    assert copy.run(copy.here / "run-with-env.sh", "check-folder", "down")[0] == 2


TARGETS = [("migrate",), ("migrate", "DB=test"), ("test",), ("test", "SUITES=api"), ("test-security",), ("seed",), ("inspector",), ("api",),
           ("worker",), ("relay-once",), ("purge-keys",)]


@pytest.mark.parametrize("target", TARGETS, ids=" ".join)
def test_make_does_not_reach_the_databases_of_another_folder(copy: Copy, target: tuple[str, ...]) -> None:
    # The Makefile looks for these first; here they do nothing.
    for program in (".venv/bin/python", ".venv/bin/revenueos-api", "tests/.venv/bin/pytest", "tests/fixtures/create_inspector_role.sh",
                    "apps/api/pyproject.toml"):
        (copy.root / program).parent.mkdir(parents=True, exist_ok=True)
        (copy.root / program).write_text("#!/bin/sh\n", encoding="utf-8")
        (copy.root / program).chmod(0o755)
    copy.containers_of(copy.other)
    code, out, calls = copy.run("make", *target)
    assert code != 0 and not calls and f"belongs to the folder {copy.other}," in out, (out, calls)
    assert not (copy.root / "build").exists() and not (copy.here / ".state").exists()
    copy.containers_of(copy.here)
    _, out, calls = copy.run("make", *target)
    assert (calls or target == ("test-security",)) and "belongs to the folder" not in out, out


def test_every_target_that_reaches_the_database_asks_first() -> None:
    """Also a new one. The question stands before the first command that gets a database URL or runs in the container."""
    reaches = re.compile(r"\$\(RUN\) (--db|--dsns|compose exec)|\$\(call (operator|before_migration|after_migration)")
    recipes = re.findall(r"^([a-z0-9-]+):.*\n((?:(?:\t.*)?\n)*)", (REPO / "Makefile").read_text(encoding="utf-8"), re.M)
    found = {name: recipe[: m.start()] for name, recipe in recipes if (m := reaches.search(recipe))}
    assert {t[0] for t in TARGETS} <= set(found)
    # check-events only reads. audit-superuser is for the gate stack only.
    assert {name for name, before in found.items() if "\t$(own_folder)\n" not in before} <= {"check-events", "audit-superuser"}


@pytest.mark.parametrize("args", [(), ("--all",)], ids=["stale ones", "all"])
def test_no_new_password_for_the_database_of_another_folder(copy: Copy, args: tuple[str, ...]) -> None:
    """Else the new passwords would be in the first copy's database and only in the second copy's .env."""
    python = copy.root / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\necho \"python $*\" >>\"$STUB/calls\"\n", encoding="utf-8")
    python.chmod(0o755)
    before = {f: f.read_bytes() for f in copy.root.rglob("*") if f.is_file()}
    copy.containers_of(copy.other)
    line = _refused(copy.run(copy.here / "rotate-local-passwords.sh", *args), copy)
    assert line.split(": ")[:2] == ["rotate-local-passwords", "refused, nothing was changed"] and f"belongs to the folder {copy.other}," in line
    assert {f: f.read_bytes() for f in copy.root.rglob("*") if f.is_file()} == before and not (copy.here / ".state").exists()
    copy.containers_of(copy.here)
    code, out, calls = copy.run(copy.here / "rotate-local-passwords.sh", *args)
    assert code == 0 and calls == [" ".join(("python -I infra/local/rotate_local_passwords.py", *args))], out


def test_a_disposable_project_of_the_rotation_test_is_not_the_local_stack(copy: Copy) -> None:
    (copy.root / ".venv/bin").mkdir(parents=True)
    (copy.root / ".venv/bin/python").symlink_to("/bin/true")
    code, out, _ = copy.run(copy.here / "rotate-local-passwords.sh", "--disposable", "revenueos-rotatetest-x", "--env-file", "x")
    assert code == 0 and not out  # docker gives no answer here, and none is asked for


@pytest.mark.parametrize("name", ["before-migration", "after-migration"])
@pytest.mark.parametrize("way", ["wrapper", "direct"])
def test_the_s02_operator_steps_do_not_reach_the_databases_of_another_folder(copy: Copy, way: str, name: str) -> None:
    """Both change something: the second one lets the purge role delete. The first steps of S03 and S04 have the same check; their
    tests stand with the persistence tests, which have the owner's word. Their second steps only compare."""
    step, env = [copy.here / "s02-operator.sh", name], {}
    passwords = {name: secrets.token_hex(16) for name in ("REVENUEOS_RELAY_PASSWORD", "REVENUEOS_PURGE_PASSWORD")}
    if way == "wrapper":
        with (copy.here / ".env").open("a", encoding="utf-8") as f:
            f.write("".join(f"\n{name}={value}\n" for name, value in passwords.items()))
        step = [copy.here / "run-with-env.sh", "--stack", "local", "--dsns", "s02-operator", *step]
    else:
        env = {"REVENUEOS_ENV": "local", "COMPOSE_PROJECT_NAME": "revenueos-local", "REVENUEOS_DB": "a", "REVENUEOS_TEST_DB": "b",
               "REVENUEOS_OPERATOR_DB": "a"} | passwords
    copy.containers_of(copy.other)
    line = _refused(copy.run(*step, **env), copy)
    assert line.startswith("s02-operator: refused") and f"belongs to the folder {copy.other}," in line
    copy.containers_of(copy.here)
    code, out, calls = copy.run(*step, **env)
    assert code == 0 and " exec -T " in calls[0], out  # the stand-in says yes to everything


def test_every_program_that_changes_the_local_stack_goes_through_the_check() -> None:
    """Who calls docker compose without run-with-env.sh: only the steps that run a command inside a container or look at one."""
    direct = [f"{f.name}: {line.strip()}" for f in [REPO / "Makefile", *sorted((REPO / LOCAL).glob("*.sh"))]
              for line in f.read_text(encoding="utf-8").splitlines()
              if "docker compose" in line and not line.lstrip().startswith("#") and f.name != "run-with-env.sh"]
    # with a project of its own (-p, or the gate's file), a text for a person, the version, or a read
    allowed = ("docker compose -p ", "docker-compose.gate.yml", "docker compose version", " exec -T ", " ps -q ", "docker compose does not answer")
    assert direct and not [line for line in direct if not any(word in line for word in allowed)]
