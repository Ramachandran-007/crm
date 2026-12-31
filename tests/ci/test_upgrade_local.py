"""``infra/local/upgrade-local.sh``: what it refuses, what it changes, and in which order (S04_LOCAL_UPGRADE.md).

No Docker and no database: the script runs in its own folder with stand-ins for ``run-with-env.sh``, ``make`` and ``docker``.
The two operator scripts are the real ones, because the question "has the owner said the word?" is theirs. The upgrade of
real databases is not proven here.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

LOCAL = Path(__file__).resolve().parents[2] / "infra" / "local"
S03, S04 = "REVENUEOS_S03_MONITOR_APPROVED", "REVENUEOS_S04_AGENT_APPROVED"
RIGHTS = "REVENUEOS_SR153_RIGHTS_APPROVED"
BOTH = {S03: "yes", S04: "yes"}
ALL_ROLES = "monitor\nagent"
# The step for the advisory locks: missing in both databases unless a file says that it is there.
LOCK_RIGHTS = "s04-operator.sh lock-rights"

RUN_WITH_ENV = r"""#!/usr/bin/env bash
set -euo pipefail
printf 'run-with-env %s\n' "$*" | sed -n 1p >>state/calls
if [[ "$*" == "--stack local check-folder" ]]; then
  [[ ! -e state/other-folder ]] || { echo "stand-in: the stack belongs to the folder /another/copy" >&2; exit 2; }
  exit 0
fi
[[ ! -e state/no-answer ]] || exit 1
[[ "$1 $2 $3" == "--stack local --db" ]] || { echo "stand-in: not the local stack: $*" >&2; exit 97; }
db="$4"; shift 4
case "$*" in
  "--dsns app "*'main(["lock-rights"])'*) [[ ! -e state/rights-no-answer ]] || exit 2; [[ ! -e "state/no-rights-$db" ]] || exit 1 ;;
  "--dsns app "*)
    missing=""
    grep -q monitor state/roles || missing=s03
    grep -q agent state/roles || missing+="${missing:+,}s04"
    [[ ! -e "state/shut-$db" ]] || missing="$(cat "state/shut-$db")"
    echo "$(cat "state/$db") ${missing:--} $(cat state/running)" ;;
  "--dsns s03-operator infra/local/s03-operator.sh before-migration") echo monitor >>state/roles; sed -i "s/s03//; s/^,//" state/shut-* 2>/dev/null || true ;;
  "--dsns s04-operator infra/local/s04-operator.sh before-migration") echo agent >>state/roles; rm -f state/shut-* ;;
  "--dsns s04-operator infra/local/s04-operator.sh lock-rights") rm -f state/no-rights-* ;;
  "--dsns s0"[34]"-operator infra/local/s0"[34]"-operator.sh after-migration") ;;
  "bash -c "*) echo "copy of $db at $(cat "state/$db")" ;;
  *) echo "stand-in: unknown call: $*" >&2; exit 98 ;;
esac
"""
MAKE = r"""#!/usr/bin/env bash
printf 'make %s\n' "$*" >>state/calls
db="${*: -1}"; db="${db#DB=}"
grep PASSWORD infra/local/.env
scheme=postgresql; word=secret-in-a-url
echo "$scheme://someone:$word@127.0.0.1/x"
[[ ! -e "state/fail-$db" ]] || { echo "migration failed"; exit 1; }
echo 0005 >"state/$db"
"""


class Place:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.env_file = root / "infra/local/.env"
        self.state = root / "state"
        self.password = os.urandom(12).hex()

    def set(self, dev: str = "0003", test: str = "0003", roles: str = "", running: str = "-") -> None:
        for name, text in {"dev": dev, "test": test, "roles": roles, "running": running}.items():
            (self.state / name).write_text(text + "\n")
        self.forget_calls()

    def without_rights(self, *databases: str) -> None:
        for db in databases:
            (self.state / f"no-rights-{db}").touch()

    def forget_calls(self) -> None:
        (self.state / "calls").write_text("")

    def run(self, mode: str, **env: str) -> subprocess.CompletedProcess[str]:
        full = {"PATH": f"{self.root}/bin:/usr/bin:/bin", "HOME": str(self.root), **env}
        script = ["bash", "infra/local/upgrade-local.sh", mode]
        return subprocess.run(script, cwd=self.root, env=full, capture_output=True, text=True, timeout=60, check=False)

    def everything(self, *but: str) -> dict[str, bytes]:
        """All files but the list of calls: a refused run must leave them as they were."""
        files = (p for p in sorted(self.root.rglob("*")) if p.is_file() and p.name not in ("calls", *but))
        return {str(p): p.read_bytes() for p in files}

    def changes(self) -> list[str]:
        calls = (self.state / "calls").read_text().splitlines()
        return [c for c in calls if "before-migration" in c or "lock-rights" in c.split("infra/local/")[-1] or c.startswith(("make", "docker")) or " bash -c" in c]


@pytest.fixture
def place(tmp_path: Path) -> Place:
    for folder in ("infra/local", "bin", "state"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("upgrade-local.sh", "local-databases.sh", "s03-operator.sh", "s04-operator.sh"):
        shutil.copy(LOCAL / name, tmp_path / "infra/local" / name)
    docker = '#!/bin/sh\necho "docker $*" >>state/calls\nexit 1\n'
    for path, text in {"infra/local/run-with-env.sh": RUN_WITH_ENV, "bin/make": MAKE, "bin/docker": docker}.items():
        (tmp_path / path).write_text(text)
        (tmp_path / path).chmod(0o755)
    here = Place(tmp_path)
    here.env_file.write_text(
        f"REVENUEOS_APP_PASSWORD={here.password}\nREVENUEOS_RELAY_PASSWORD={here.password}r\n# end\n"
    )
    here.set()
    return here


def unchanged(place: Place, *words: str, mode: str = "run", code: int = 2, **env: str) -> None:
    before = place.everything()
    done = place.run(mode, **env)
    said = done.stdout + done.stderr
    assert done.returncode == code, said
    for word in words:
        assert word in said
    assert "DONE" not in said and place.password not in said
    assert place.everything() == before and place.changes() == []


@pytest.mark.parametrize(
    ("dev", "roles", "env", "names"),
    [
        ("0003", "", {}, "of S03 and S04 is approved"),
        ("0003", "", {S03: "yes"}, "of S04 is approved"),
        ("0003", "", {S04: "yes"}, "of S03 is approved"),
        ("0003", "", {S03: "yes", S04: "YES"}, "of S04 is approved"),
        ("0002", "", {S03: "yes"}, "of S04 is approved"),
        ("0004", "monitor", {}, "of S04 is approved"),
        ("0004", "monitor", {S03: "yes"}, "of S04 is approved"),
    ],
)
def test_without_each_word_that_is_needed_nothing_changes(
    place: Place, dev: str, roles: str, env: dict[str, str], names: str
) -> None:
    place.set(dev, dev, roles)
    unchanged(place, "STOPPED, nothing was changed", names, **env)
    done = place.run("run", **env)
    assert "APPROVED" not in done.stdout + done.stderr  # it does not say what the word is


@pytest.mark.parametrize("login", ["revenueos_app", "revenueos_relay"])
def test_a_program_that_is_still_connected_stops_it(place: Place, login: str) -> None:
    place.set(running=login)
    unchanged(place, "still running", login, **BOTH)


def test_the_stack_of_another_copy_is_left_alone(place: Place) -> None:
    """SR-150. The guard is in run-with-env.sh; here: it is asked before the first change, and its answer counts."""
    (place.state / "other-folder").touch()
    unchanged(place, "belongs to the folder /another/copy", **BOTH)


@pytest.mark.parametrize("mode", ["run", "status"])
def test_an_unknown_revision_stops_it(place: Place, mode: str) -> None:
    place.set(dev="0006", test="0005", roles=ALL_ROLES)
    unchanged(place, "newer than this copy", mode=mode, **BOTH)


def test_no_answer_ci_an_example_password_and_a_link_stop_it(place: Place) -> None:
    unchanged(place, "never for CI", CI="true", **BOTH)
    (place.state / "no-answer").touch()
    unchanged(place, "did not answer", **BOTH)
    (place.state / "no-answer").unlink()
    place.env_file.write_text(place.env_file.read_text() + "REVENUEOS_AGENT_PASSWORD=example-local-agent-password\n")
    unchanged(place, "rotate-local-passwords", **BOTH)
    place.env_file.rename(place.root / "elsewhere")
    place.env_file.symlink_to(place.root / "elsewhere")
    unchanged(place, "not a plain file", **BOTH)


@pytest.mark.parametrize(
    ("dev", "test", "roles", "words", "code"),
    [
        ("none", "0002", "", ("empty (revision none)", "S01 (revision 0002)"), 3),
        ("0003", "0003", "", ("S02 (revision 0003)",), 3),
        ("0004", "0004", "monitor", ("S03 (revision 0004)",), 3),
        ("0005", "0004", ALL_ROLES, ("S04 (revision 0005)", "S03 (revision 0004)"), 3),
        ("0005", "0005", ALL_ROLES, ("Nothing to do",), 0),
    ],
)
def test_status_changes_nothing(
    place: Place, dev: str, test: str, roles: str, words: tuple[str, ...], code: int
) -> None:
    place.set(dev, test, roles)
    unchanged(place, *words, mode="status", code=code, **BOTH)


@pytest.mark.parametrize(
    ("dev", "test", "roles"),
    [("0002", "0002", ""), ("0003", "0003", ""), ("0004", "0004", "monitor"), ("none", "0002", ""), ("none", "0005", ALL_ROLES),
     ("0002", "0004", "monitor")],
)  # fmt: skip
def test_from_every_starting_point(place: Place, dev: str, test: str, roles: str) -> None:
    place.set(dev, test, roles)
    old = place.env_file.read_text()
    done = place.run("run", **BOTH)
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    changes = place.changes()
    roles_made = [c for c in changes if "before-migration" in c]
    wanted = [stage for stage, role in (("s03", "monitor"), ("s04", "agent")) if role not in roles]
    assert [c.split("infra/local/")[1] for c in roles_made] == [
        f"{stage}-operator.sh before-migration" for stage in wanted
    ]
    assert changes[: len(roles_made)] == roles_made  # the roles come first
    to_do = [(db, at) for db, at in (("dev", dev), ("test", test)) if at != "0005"]
    rest = changes[len(roles_made) :]
    assert [c.split()[0] for c in rest] == ["run-with-env", "make"] * len(to_do)  # a copy, then the migration
    assert rest[1::2] == [f"make --no-print-directory migrate STACK=local DB={db}" for db, _ in to_do]
    copies = sorted((place.root / "infra/local/.state").glob("*"))
    assert [c.read_text() for c in copies] == [f"copy of {db} at {at}\n" for db, at in to_do]
    new = place.env_file.read_text()
    assert new.startswith(old) and new[len(old) :].count("_PASSWORD=") == 3  # purge, monitor, agent
    log = place.root / "build/upgrade-local/log.txt"
    for path in (*copies, place.env_file, log):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    values = [line.split("=")[1] for line in new.splitlines() if "_PASSWORD=" in line]
    for text in (log.read_text(), done.stdout):
        assert not [v for v in values if v in text] and "secret-in-a-url" not in text
    assert "(password)" in log.read_text()  # the stand-in for make had printed them

    before = place.everything("log.txt")
    place.forget_calls()
    again = place.run("run")  # the word is not needed any more
    assert again.returncode == 0 and "Nothing was changed." in again.stdout
    assert place.changes() == [] and place.everything("log.txt") == before


def test_after_a_failure_it_says_what_is_where_and_the_same_command_goes_on(place: Place) -> None:
    (place.state / "fail-test").touch()
    done = place.run("run", **BOTH)
    assert done.returncode == 1 and "migration failed" in done.stderr
    assert "Your database:       S04 (revision 0005)" in done.stderr
    assert "Your test database:  S02 (revision 0003)" in done.stderr
    env_file = place.env_file.read_text()
    assert not [v for line in env_file.splitlines() if "=" in line and (v := line.split("=")[1]) in done.stderr]
    (place.state / "fail-test").unlink()
    place.forget_calls()
    assert place.run("run", **BOTH).returncode == 0
    changes = place.changes()
    assert [c for c in changes if c.startswith("make")] == ["make --no-print-directory migrate STACK=local DB=test"]
    assert not [c for c in changes if "before-migration" in c] and place.env_file.read_text() == env_file


# ---- SR-153: the rights to advisory locks ------------------------------------------------------------------------------


@pytest.mark.parametrize("databases", [("dev",), ("test",), ("dev", "test")], ids="+".join)
def test_a_finished_stack_without_the_rights_gets_only_that_step(place: Place, databases: tuple[str, ...]) -> None:
    """The one command that the owner runs after the merge of SR-153."""
    place.set("0005", "0005", ALL_ROLES)
    place.without_rights(*databases)
    done = place.run("run", **{RIGHTS: "yes"})
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    assert [c.split("infra/local/")[1] for c in place.changes()] == [LOCK_RIGHTS]
    assert not (place.root / "infra/local/.state").exists()  # no copy: no row changes
    place.forget_calls()
    again = place.run("run")
    assert again.returncode == 0 and "Nothing was changed." in again.stdout and place.changes() == []


@pytest.mark.parametrize("env", [{}, BOTH, {RIGHTS: "YES"}], ids=["no word", "the words of S03 and S04", "YES"])
def test_the_step_for_the_locks_needs_its_own_word(place: Place, env: dict[str, str]) -> None:
    place.set("0005", "0005", ALL_ROLES)
    place.without_rights("dev", "test")
    unchanged(place, "STOPPED, nothing was changed", "of SR-153 is approved", **env)
    assert "APPROVED" not in place.run("run", **env).stderr


def test_the_names_of_the_databases_in_the_terminal_do_not_start_the_step_early(place: Place) -> None:
    """The question whether the owner has said the word must never do the step itself."""
    place.set("0005", "0005", ALL_ROLES, running="revenueos_app")
    place.without_rights("dev")
    names = {"REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": "revenueos_test"}
    unchanged(place, "still running", **{RIGHTS: "yes"}, **names)
    place.set("0005", "0005", ALL_ROLES)
    assert place.run("run", **{RIGHTS: "yes"}, **names).returncode == 0
    assert not [c for c in place.changes() if c.startswith("docker")]


@pytest.mark.parametrize("env", [BOTH, {S03: "yes", RIGHTS: "yes"}], ids=["not for the locks", "not for the agent"])
def test_from_s02_all_three_words_are_needed(place: Place, env: dict[str, str]) -> None:
    place.without_rights("dev", "test")
    unchanged(place, "STOPPED, nothing was changed", "of S04 is approved" if RIGHTS in env else "of SR-153 is approved", **env)


def test_from_s02_the_rights_come_after_the_roles_and_before_the_migration(place: Place) -> None:
    place.without_rights("dev", "test")
    done = place.run("run", **BOTH, **{RIGHTS: "yes"})
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    steps = [c.split("infra/local/")[1] for c in place.changes() if "-operator.sh" in c]
    assert steps == ["s03-operator.sh before-migration", "s04-operator.sh before-migration", LOCK_RIGHTS]
    assert [i for i, c in enumerate(place.changes()) if c.startswith("make")][0] > 2


def test_status_names_the_missing_step_and_no_answer_stops(place: Place) -> None:
    place.set("0005", "0005", ALL_ROLES)
    place.without_rights("test")
    unchanged(place, "advisory locks (SR-153) is missing", "Only the step for the advisory locks is needed", mode="status", code=3)
    (place.state / "rights-no-answer").touch()
    unchanged(place, "did not answer", mode="status")
    unchanged(place, "did not answer", **{RIGHTS: "yes"})


# ---- J-12: an old copy that was put back ---------------------------------------------------------------------------------


@pytest.mark.parametrize("db", ["dev", "test"])
def test_a_login_that_one_database_does_not_know_gets_its_step_again(place: Place, db: str) -> None:
    """``put-back.sh`` brings the old rights back: the login is there, but this one database does not let it in."""
    place.set(**{"dev": "0005", "test": "0005", db: "0003"}, roles=ALL_ROLES)
    (place.state / f"shut-{db}").write_text("s03,s04\n")
    place.without_rights(db)
    unchanged(place, "of S03 and S04 and SR-153 is approved")
    done = place.run("run", **BOTH, **{RIGHTS: "yes"})
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    changes = [c.split("infra/local/")[-1] for c in place.changes()]
    assert changes[:3] == ["s03-operator.sh before-migration", "s04-operator.sh before-migration", LOCK_RIGHTS]
    assert changes[-1] == f"make --no-print-directory migrate STACK=local DB={db}" and len(changes) == 5
