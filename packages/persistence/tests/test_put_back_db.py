"""``infra/local/put-back.sh``: an old copy goes into the place of the present database, or nothing changes (J-12).

The real script, in a folder of its own, against a throwaway stack. The way before it deleted the present database first and
looked at the copy later.
"""

from __future__ import annotations

import base64
import os
import shutil
import signal
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import text
from stack_testkit import LOCAL, REPO, S02_HEAD, Stack, add_goal, add_roles, clean_env, new_stack, run_stubbed, stub_env

from revenueos_persistence import tenant_transaction

DB = "revenueos_test"
TENANT = uuid.UUID("0f1f2f3f-0000-4000-8000-0000000000a1")


class Place:
    """A folder with the script and with copies, and the stack."""

    def __init__(self, root: Path, stack: Stack) -> None:
        self.root, self.stack = root, stack
        self.copies = root / "infra/local/.state"
        self.copies.mkdir(parents=True)
        for name in ("put-back.sh", "local-databases.sh", "stack-folder.sh"):
            shutil.copy(LOCAL / name, root / "infra/local" / name)
        self.program = root / "infra/local/put-back.sh"

    def patch(self, old: str, new: str) -> None:
        source = self.program.read_text(encoding="utf-8")
        assert source.count(old) == 1, old
        self.program.write_text(source.replace(old, new), encoding="utf-8")

    def inside(self, script: str, *args: str) -> str:
        r = self.stack.compose("exec", "-T", "postgres", "bash", "-c", f"set -euo pipefail; {script}", "_", *args)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def copy(self, name: str = "before-s04-test-20260101T000000Z.dump") -> Path:
        """With the function that ``upgrade-local.sh`` uses."""
        env = clean_env() | {
            "COMPOSE_PROJECT_NAME": self.stack.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
            "REVENUEOS_COMPOSE_ENV_FILE": str(self.stack.env_file),
        }
        command = ["bash", "-c", '. "$1"; dump_database "$2"', "_", str(LOCAL / "local-databases.sh"), DB]
        r = subprocess.run(command, env=env, capture_output=True, timeout=60, check=False)
        assert r.returncode == 0, r.stderr
        file = self.copies / name
        file.write_bytes(r.stdout)
        return file

    def databases(self) -> list[str]:
        return self.stack.as_operator("SELECT datname FROM pg_database WHERE datname LIKE 'revenueos%' ORDER BY 1").split()

    def content(self, database: str = DB) -> str:
        script = 'pg_dump -U "$POSTGRES_USER" "$1" | grep -avE "restrict |^-- Dumped" | sha256sum'
        return self.inside(script, database)

    def run(self, file: Path | str, **env: str | None) -> subprocess.CompletedProcess[str]:
        r = self.stack.script(self.program, str(file), **env)
        assert not any(p in r.stdout + r.stderr for p in self.stack.pw.values())
        return r

    def nothing_changes(self, file: Path | str, code: int, *words: str, **env: str | None) -> None:
        content, databases = self.content(), self.databases()
        r = self.run(file, **env)
        assert r.returncode == code, r.stdout + r.stderr
        for word in words:
            assert word in r.stderr, r.stderr
        assert "DONE" not in r.stdout and (self.content(), self.databases()) == (content, databases)
        if code == 2:
            assert "nothing was changed" in r.stderr and not list(self.copies.glob("before-put-back-*"))


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    for s in new_stack(tmp_path_factory.mktemp("putback")):
        yield add_roles(s)


@pytest.fixture
def place(stack: Stack, tmp_path: Path) -> Iterator[Place]:
    stack.reset("head")
    assert stack.operator("after-migration").returncode == 0
    with stack.engines["owner"].begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(TENANT)})
        c.execute(text("INSERT INTO tenants (id, legal_name, region, status) VALUES (:t, 'Synthetic', 'in-synthetic', 'active')"), {"t": TENANT})
    add_goal(stack, TENANT)
    here = Place(tmp_path, stack)
    yield here
    for name in here.databases():
        if "_old_" in name or "_new_" in name:
            stack.compose("exec", "-T", "postgres", "bash", "-c", 'dropdb -U "$POSTGRES_USER" "$1"', "_", name)


def goals(stack: Stack) -> int:
    with tenant_transaction(stack.engines["app"], TENANT) as c:
        return int(c.execute(text("SELECT count(*) FROM goals")).scalar_one())


def test_a_good_copy_takes_the_place_and_the_present_database_stays(place: Place) -> None:
    stack, file = place.stack, place.copy()
    then = place.content()
    add_goal(stack, TENANT)
    now = place.content()
    assert goals(stack) == 2 and now != then

    r = place.run(file)
    assert (r.returncode, r.stderr) == (0, ""), r.stderr
    assert "put-back: DONE" in r.stdout and "Do NOT start 'make worker' yet" in r.stdout
    assert place.content() == then and goals(stack) == 1  # the app role gets in, with its own rights
    (old,) = [d for d in place.databases() if "_old_" in d]
    assert old in r.stdout and place.content(old) == now
    assert place.databases() == ["revenueos", DB, old]
    assert stack.s04("after-migration").returncode == 0, "the rights are the reviewed ones"
    (saved,) = place.copies.glob("before-put-back-test-*.dump")
    assert saved.stat().st_mode & 0o777 == 0o600 and str(saved.name) in r.stdout
    log = place.root / "build/put-back/log.txt"
    assert log.stat().st_mode & 0o777 == 0o600 and [p.name for p in log.parent.iterdir()] == ["log.txt"]

    # And back again, with the copy that it has saved.
    time.sleep(1)  # the names have the time in seconds
    again = place.run(saved)
    assert again.returncode == 0, again.stderr
    assert place.content() == now and goals(stack) == 2


@pytest.mark.parametrize("left", [0, 100, 0.03, 0.5, 0.95, -200, -20, -1])
def test_a_copy_that_was_cut_off(place: Place, left: float) -> None:
    file = place.copy()
    whole = file.read_bytes()
    size = int(len(whole) * left) if 0 < left < 1 else int(left) if left >= 0 else len(whole) + int(left)
    file.write_bytes(whole[:size])
    place.nothing_changes(file, 2, "the copy cannot be read")


def test_a_broken_byte_in_a_row(place: Place) -> None:
    file = place.copy()
    data = bytearray(file.read_bytes())
    middle = int(len(data) * 0.97)
    data[middle : middle + 40] = bytes(40)
    file.write_bytes(data)
    place.nothing_changes(file, 2, "the copy cannot be read")


@pytest.mark.parametrize(
    ("instead", "error"),
    [("zz1f2f3f", 'invalid input syntax for type uuid: "zz1f2f3f'), ("1f1f2f3f", "violates foreign key constraint")],
    ids=["not a value", "points to nothing"],
)
def test_a_damaged_copy_that_can_be_read_to_its_end(place: Place, instead: str, error: str) -> None:
    """Only loading finds it. A copy that is not compressed has no checksums, so the look at the start sees nothing wrong."""
    damaged = place.copies / "damaged.dump"
    script = 'pg_dump -U "$POSTGRES_USER" --format=custom --compress=0 --create "$1" | base64 -w0'
    data = base64.b64decode(place.inside(script, DB))
    row = f"{str(TENANT)[8:]}\tSynthetic\t".encode()
    assert data.count(b"0f1f2f3f" + row) == 1
    damaged.write_bytes(data.replace(b"0f1f2f3f" + row, instead.encode() + row))
    place.nothing_changes(damaged, 1, "the copy could not be loaded", error, f"Your present database {DB} is as it was")
    log = (place.root / "build/put-back/log.txt").read_text(encoding="utf-8")
    assert "errors ignored on restore" not in log, "it went on after the first error"
    damaged.write_bytes(data)
    assert place.run(damaged).returncode == 0, "the damage was the only reason"


def test_a_copy_with_a_setting_for_the_database_itself(place: Place) -> None:
    """Such a command names the database, and this program would run it against the present one."""
    place.stack.as_operator(f"ALTER DATABASE {DB} SET work_mem = '8MB'")
    try:
        place.nothing_changes(place.copy(), 2, "a setting for the database itself that this program does not know")
    finally:
        place.stack.as_operator(f"ALTER DATABASE {DB} RESET work_mem")


def test_a_role_of_the_copy_is_missing(place: Place) -> None:
    place.stack.as_operator("CREATE ROLE gone_role; GRANT SELECT ON goals TO gone_role")
    file = place.copy()
    place.stack.as_operator("DROP OWNED BY gone_role; DROP ROLE gone_role")
    place.nothing_changes(file, 1, 'the role "gone_role" does not exist', f"Your present database {DB} is as it was")


def test_a_program_is_connected(place: Place) -> None:
    file = place.copy()
    with place.stack.engines["app"].connect() as c:
        c.execute(text("SELECT 1"))
        place.nothing_changes(file, 2, "a program is still connected", "revenueos_app")


def test_a_program_connects_while_the_copy_is_loaded(place: Place) -> None:
    file = place.copy()
    place.patch('who="$(connected)" || refuse "the database did not answer"\n', 'who=""\n')
    with place.stack.engines["app"].connect() as c:
        c.execute(text("SELECT 1"))
        place.nothing_changes(file, 1, "the names could not be swapped", "revenueos_app")


def test_too_little_space_for_the_database(place: Place) -> None:
    file = place.copy()
    free = int(place.inside('df -Pk "$PGDATA" | tail -n 1 | awk "{print \\$4}"'))
    place.inside('fallocate -l "$1"K "$PGDATA/filler"', str(free - 60_000))
    try:
        place.nothing_changes(file, 2, "too little space for the database", "MB are needed")
    finally:
        place.inside('rm "$PGDATA/filler"')


def test_too_little_space_for_the_copy_of_the_present_state(place: Place) -> None:
    stub = place.root / "bin/df"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted'\necho '/dev/x 100 90 10 90% /'\n")
    stub.chmod(0o755)
    place.nothing_changes(place.copy(), 2, "too little space in infra/local/.state", PATH=f"{stub.parent}:{os.environ['PATH']}")


@pytest.mark.parametrize(
    ("wrong", "right", "words"),
    [
        ("ALTER TABLE goals NO FORCE ROW LEVEL SECURITY", "SELECT 1", "table goals has no row rules in force"),
        ("ALTER TABLE goals DISABLE ROW LEVEL SECURITY", "SELECT 1", "table goals has no row rules in force"),
        ("UPDATE alembic_version SET version_num = '0099_later'", "SELECT 1", "the revision '0099'"),
        ("ALTER ROLE revenueos_relay BYPASSRLS", "ALTER ROLE revenueos_relay NOBYPASSRLS", "the role revenueos_relay is a superuser or passes"),
    ],
    ids=["not forced", "off", "newer", "role"],
)  # fmt: skip
def test_a_copy_that_is_not_as_it_must_be(place: Place, wrong: str, right: str, words: str) -> None:
    place.stack.as_operator(wrong)
    try:
        place.nothing_changes(place.copy(), 1, words, "is as it was")
    finally:
        place.stack.as_operator(right)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ("UPDATE tenants SET status = 'suspended';", "the new database is not the same as the copy"),
        ("GRANT SELECT ON goals TO PUBLIC;", "the new database is not the same as the copy"),
        ("DROP POLICY goals_agent_open ON goals;", "the new database is not the same as the copy"),
        ("GRANT CONNECT ON DATABASE :\"new\" TO PUBLIC;", "the rights on the new database are not those of the copy"),
    ],
    ids=["row", "right", "row rule", "right to connect"],
)  # fmt: skip
def test_the_comparison_finds_a_difference(place: Place, change: str, words: str) -> None:
    line = 'echo "- compare the new database with the copy; look at the revision, the row rules and the roles"\n'
    make = f"sql \"$NEW\" >>\"$LOG\" 2>&1 <<'X' || failed 'could not be made different'\nSELECT current_database() AS new \\gset\n{change}\nX\n"
    place.patch(line, make + line)
    place.nothing_changes(place.copy(), 1, words, "is as it was")


def stop_at_the_mark(place: Place, file: Path, first: Callable[[], object] = lambda: None) -> str:
    """Ctrl-C in the terminal, as soon as the program has made the file ``here``. Returns what it says after that."""
    s = place.stack
    env = clean_env() | {
        "REVENUEOS_ENV": "test", "COMPOSE_PROJECT_NAME": s.project, "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
        "REVENUEOS_COMPOSE_ENV_FILE": str(s.env_file), "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": DB,
    }  # fmt: skip
    p = subprocess.Popen([str(place.program), str(file)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    for _ in range(600):
        if (place.root / "build/put-back/here").exists():
            break
        time.sleep(0.1)
    first()
    time.sleep(1)
    os.killpg(p.pid, signal.SIGINT)
    out, _ = p.communicate(timeout=60)
    assert p.returncode == 1 and "DONE" not in out, out
    return out[out.index("put-back: STOPPED by you. ") :]


HERE = "touch build/put-back/here; "
IN_PLACE = "the present database is still in place"
SWAPPED = "the copy is in place, the old one is kept as "


@pytest.mark.parametrize(
    "line",
    ["there=\"$(sql postgres <<<\"SELECT count(*) FROM pg_database WHERE datname = '$DB';\"", 'echo "- load the old copy into a new',
     "if ! inside 'exec pg_restore --username ",
     'echo "- compare the new database with the copy;', 'echo "- swap the names: $DB becomes'],
    ids=["looking", "saved", "loading", "loaded", "compared"],
)  # fmt: skip
def test_stopped_before_the_swap(place: Place, line: str) -> None:
    file, content = place.copy(), place.content()
    if line.startswith("if ! inside"):  # while the copy is loaded: the output goes to the log then
        place.patch(line, HERE + line.replace("exec pg_restore", "sleep 5; exec pg_restore"))
    else:
        place.patch(line, f"{HERE}sleep 60\n{line}")
    said = stop_at_the_mark(place, file)
    assert f"put-back: {IN_PLACE}, {DB} is as it was. " in said and "repeat the same command" in said and SWAPPED not in said, said
    assert place.content() == content and place.databases() == ["revenueos", DB]


def stop_while_a_swap_goes_on(place: Place, file: Path, order: str) -> str:
    """In the container the swap runs on for some seconds, after the program that asked for it is gone."""
    with ThreadPoolExecutor(1) as pool:
        swaps: list[Future[str]] = []

        def swap() -> None:
            (new,) = [d for d in place.databases() if "_new_" in d]
            first = f'ALTER DATABASE {DB} RENAME TO "{new.replace("_new_", "_old_")}"'
            sql = order.format(first=first, second=f'ALTER DATABASE "{new}" RENAME TO {DB}')
            swaps.append(pool.submit(place.stack.as_operator, sql, "postgres"))

        said = stop_at_the_mark(place, file, swap)
        swaps[0].exception(timeout=30)
    return said


@pytest.mark.parametrize(
    "line", ['SWAPPED=yes\necho "  ok"\n', 'echo "  ok"\n\ncat <<EOF', "if ! sql postgres >>"], ids=["after", "known", "during"]
)
def test_stopped_in_the_swap(place: Place, line: str) -> None:
    file, then = place.copy(), place.content()
    add_goal(place.stack, TENANT)
    now = place.content()
    place.patch(line, f"{HERE}sleep 60\n{line}")
    if line.startswith("if ! sql"):
        said = stop_while_a_swap_goes_on(place, file, "{first}; {second}; SELECT pg_sleep(6)")
    else:
        said = stop_at_the_mark(place, file)
    (old,) = [d for d in place.databases() if "_old_" in d]
    assert place.databases() == ["revenueos", DB, old] and (place.content(), place.content(old)) == (then, now)
    (saved,) = place.copies.glob("before-put-back-test-*.dump")
    assert f"put-back: {SWAPPED}{old}, and as the file infra/local/.state/{saved.name}. Do NOT start 'make worker' yet." in said, said
    assert IN_PLACE not in said


def test_stopped_when_the_swap_has_only_one_name(place: Place) -> None:
    file, now = place.copy(), place.content()
    place.patch("if ! sql postgres >>", f"{HERE}sleep 60\nif ! sql postgres >>")
    said = stop_while_a_swap_goes_on(place, file, "{first}; SELECT pg_sleep(6); {second}")
    assert IN_PLACE in said and SWAPPED not in said, said
    assert place.content() == now and place.databases() == ["revenueos", DB]


def test_the_second_name_cannot_be_given(place: Place) -> None:
    """Both names or none: the present database has its own name again, with its rows, although it had given it up already."""
    line = 'ALTER DATABASE "$NEW" RENAME TO "$DB";\n'
    # The name is taken: another database stands there. The first statement is as it is in the program.
    place.patch(line, line.replace("$DB", "revenueos"))
    file = place.copy()
    add_goal(place.stack, TENANT)
    try:
        place.nothing_changes(file, 1, "the names could not be swapped", f"Your present database {DB} is as it was")
        assert 'database "revenueos" already exists' in (place.root / "build/put-back/log.txt").read_text(encoding="utf-8")
        assert goals(place.stack) == 2
    finally:
        there = place.stack.as_operator("SELECT datname FROM pg_database", "postgres").split()
        if DB not in there:  # then no other test finds its database
            (old,) = (d for d in there if d.startswith(f"{DB}_old_"))
            place.stack.as_operator(f'ALTER DATABASE "{old}" RENAME TO {DB}', "postgres")


def test_stopped_while_the_program_waits_for_the_swap(place: Place) -> None:
    """The output goes to the log at this moment. Whichever way the swap ends, what the program says is what is there."""
    file, then = place.copy(), place.content()
    add_goal(place.stack, TENANT)
    now = place.content()
    place.patch('ALTER DATABASE "$NEW" RENAME TO "$DB";\n', 'SELECT pg_sleep(5);\nALTER DATABASE "$NEW" RENAME TO "$DB";\n')
    place.patch("if ! sql postgres >>", f"{HERE}if ! sql postgres >>")
    said = stop_at_the_mark(place, file)
    time.sleep(6)  # and nothing follows later
    swapped = any("_old_" in d for d in place.databases())
    assert (SWAPPED in said, IN_PLACE in said) == (swapped, not swapped), said
    assert place.content() == (then if swapped else now) and not any("_new_" in d for d in place.databases())


def test_stopped_and_the_database_does_not_answer(place: Place) -> None:
    file = place.copy()
    place.patch('echo "- swap the names: $DB becomes', f'sql() {{ false; }}; {HERE}sleep 60\necho "- swap the names: $DB becomes')
    said = stop_at_the_mark(place, file)
    assert "it is not known which one is in place. Nothing is lost" in said and "make up" in said, said
    assert IN_PLACE not in said and SWAPPED not in said


def test_an_older_copy_can_be_upgraded_again(place: Place) -> None:
    """The case of the runbook: the copy from before S04. The logins that came later need their operator steps once more."""
    stack = place.stack
    now = place.copy("now.dump")
    stack.reset(S02_HEAD)
    stack.as_operator(f"REVOKE CONNECT ON DATABASE {DB} FROM revenueos_monitor, revenueos_agent; "
                      "REVOKE USAGE ON SCHEMA public FROM revenueos_monitor, revenueos_agent")  # fmt: skip
    old = place.copy()
    assert place.run(now).returncode == 0
    time.sleep(1)
    r = place.run(old)
    assert r.returncode == 0 and "holds the copy now (S02, revision 0003)" in r.stdout, r.stdout + r.stderr
    assert stack.version() == S02_HEAD
    for step in (stack.operator, stack.s03, stack.s04):
        assert step("before-migration").returncode == 0
    up = stack.migrate("upgrade", "head")
    assert up.returncode == 0, up.stderr
    for step in (stack.operator, stack.s03, stack.s04):
        done = step("after-migration")
        assert done.returncode == 0, done.stderr


def test_what_it_refuses_before_it_reads_anything(place: Place, tmp_path: Path) -> None:
    file = place.copy()
    outside = tmp_path / file.name
    shutil.copy(file, outside)
    link = place.copies / "link.dump"
    link.symlink_to(file)
    place.nothing_changes(place.copies / "none.dump", 2, "there is no file")
    place.nothing_changes(outside, 2, "must be a .dump file in infra/local/.state")
    place.nothing_changes(link, 2, "is not a plain file")
    place.nothing_changes(file, 2, "not one of", REVENUEOS_TEST_DB="another", REVENUEOS_DB="revenueos")
    place.nothing_changes(file, 2, "not local or test", REVENUEOS_ENV=None)
    place.nothing_changes(file, 2, "COMPOSE_PROJECT_NAME", COMPOSE_PROJECT_NAME=None)
    place.nothing_changes(file, 2, "in CI", COMPOSE_PROJECT_NAME="revenueos-local", CI="true")


def test_the_stack_of_another_folder_is_left_alone(place: Place, tmp_path: Path) -> None:
    file = place.copy()
    env = stub_env(tmp_path, "agent") | {"COMPOSE_PROJECT_NAME": "revenueos-local", "STUB_FOLDER": "/another/copy/infra/local"}
    env = {k: v for k, v in env.items() if k not in ("CI", "GITHUB_ACTIONS")}
    r, calls = run_stubbed(env, str(place.program), str(file))
    assert r.returncode == 2 and "belongs to the folder /another/copy/infra/local" in r.stderr, r.stderr
    assert calls and not [c for c in calls if " exec " in c]
    assert (REPO / "infra/local/put-back.sh").stat().st_mode & 0o111
