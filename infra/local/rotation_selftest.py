"""SR-22(a): automated test of the local password-rotation tool, on a DISPOSABLE project only.

    make test-rotation          # == .venv/bin/python -I infra/local/rotation_selftest.py

What it touches, and nothing else:
  * a throwaway compose project ``revenueos-rotatetest-st<random>`` built from the base compose file
    plus the gate override (tmpfs data: nothing survives ``down``; no named volume is mounted), on a
    free 127.0.0.1 port that is neither the dev (55432) nor the gate (25433) port;
  * an env file generated from ``infra/local/.env.example`` (NEVER ``infra/local/.env``) in a private
    temporary directory (``/dev/shm`` when available, mode 700), removed at the end.
It never reads or writes ``infra/local/.env`` (it only compares its inode/mtime/size before and after),
never touches the ``revenueos-local`` or ``revenueos-gate`` projects, and does not take the
operator's rotation lock (it runs ``rotate_local_passwords.py`` directly, so a real rotation running at
the same time is not blocked).

Cases (the tool is the system under test; every check is independent of the tool's own output where
possible: logins are re-tried here over TCP with psycopg):
  R  refusal guards, each exit 2 with the env file byte-identical, no pending file, and the roles still
     accepting their original values: CI=1, GITHUB_ACTIONS=true, --disposable revenueos-gate /
     revenueos-local / a malformed name / a project with no container, --env-file without --disposable,
     --disposable with infra/local/.env, the dev port, a port that is not the published one,
     REVENUEOS_ENV other than local;
  S  stale detection: one value per reason (placeholder ``example-*``, ``*-not-a-secret``, shorter
     than 24 characters, present in this repository) is rotated with that reason;
  M  an older env file: without the relay, purge, monitor and agent lines (before S02), without the
     monitor and agent lines (before S03), and without only the agent line (before S04), the missing
     ones are added with random values, and the roles converge;
  N  new works / old fails: owner, app, inspector, relay, purge, monitor and agent log in with the new values and are
     refused with the replaced ones; the superuser's stored verifier matches (never tried over TCP: A-13);
  I  idempotency: a second run keeps all eight ("fresh, kept"), rotates 0 and leaves the file
     byte-identical; ``--all`` then rotates all eight again;
  C  crash-resume: an ``.rotate-pending`` file left (C1) before the database change, with lax mode
     (tightened to 600), and (C2) after the database change but before the rename, is resumed to
     the same end state; (C3) an invalid pending file is refused without touching the database;
  H  hygiene: no old or new value and no SCRAM verifier in the tool's output or the server log; the
     env file stays mode 600.
Exit: 0 PASS, 1 FAIL, 2 BLOCKED (prerequisite missing, or running in CI where the tool refuses by
design). Never prints a password.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

LOCAL_DIR = Path(__file__).resolve().parent
ROOT = LOCAL_DIR.parents[1]
sys.path.insert(0, str(LOCAL_DIR))
import rotate_local_passwords as rot  # noqa: E402  (the system under test; path set just above)
from free_test_port import free_test_ports  # noqa: E402

TOOL = LOCAL_DIR / "rotate_local_passwords.py"
EXAMPLE = LOCAL_DIR / ".env.example"
REAL_ENV = LOCAL_DIR / ".env"
SU, OWNER, APP, INSP, RELAY, PURGE, MONITOR, AGENT = rot.PW_KEYS
PROG = "rotation-selftest"


class Blocked(Exception):
    pass


def say(msg: str) -> None:
    print(f"{PROG}: {msg}", flush=True)


class Run:
    """Collects results; a failed check never stops the run, so every case is reported."""

    def __init__(self) -> None:
        self.failed: list[str] = []
        self.passed = 0
        self.secrets: set[str] = set()   # every value used; must never be printed by the tool

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            say(f"ok    {label}")
        else:
            self.failed.append(label)
            say(f"FAIL  {label}{': ' + detail if detail else ''}")
        return ok


def clean_env(project: str | None = None, **extra: str) -> dict[str, str]:
    """No inherited credential, compose or REVENUEOS_* variable may steer docker compose or the tool."""
    drop = re.compile(r"(PASSWORD|DATABASE_URL)$|^POSTGRES_|^PG|^ROT_|^COMPOSE_|^REVENUEOS_|^CI$|^GITHUB_ACTIONS$")
    env = {k: v for k, v in os.environ.items() if not drop.search(k)}
    if project:
        env["COMPOSE_PROJECT_NAME"] = project
    env.update(extra)
    return env


def compose(project: str, env_file: Path) -> list[str]:
    return ["docker", "compose", "-p", project, "-f", str(rot.BASE_COMPOSE), "-f", str(rot.GATE_COMPOSE),
            "--env-file", str(env_file)]


def free_port() -> int:
    try:
        return free_test_ports(1)[0]  # its range holds neither the dev nor the gate port
    except RuntimeError as exc:
        raise Blocked(str(exc)) from None


def real_env_stamp() -> tuple[int, int, int] | None:
    """Identity of infra/local/.env WITHOUT reading it (inode, mtime_ns, size)."""
    try:
        st = REAL_ENV.stat()
    except FileNotFoundError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def repo_value() -> str:
    """A >= 24-character value that certainly occurs in this repository (a baseline commit SHA)."""
    entries = json.loads((ROOT / ".gitleaks-baseline.json").read_text())
    value = str(entries[0]["Commit"])
    if not (rot.PW_OK.fullmatch(value) and len(value) >= 24):
        raise Blocked("cannot derive an in-repository test value")
    return value


def main() -> int:
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        say("BLOCKED: the rotation tool refuses to run in CI by design (local developer stack only); "
            "run 'make test-rotation' on a developer machine")
        return 2
    if shutil.which("docker") is None:
        say("BLOCKED: docker not found")
        return 2
    os.umask(0o077)
    r = Run()
    project = f"revenueos-rotatetest-st{secrets.token_hex(4)}"
    assert rot.DISPOSABLE_PROJECT.fullmatch(project)
    shm = Path("/dev/shm")  # noqa: S108 (RAM-backed; mkdtemp below creates a private 0700 directory)
    work = Path(tempfile.mkdtemp(prefix="revenueos-rotatetest-",
                                 dir=str(shm) if shm.is_dir() and os.access(shm, os.W_OK) else None))
    os.chmod(work, 0o700)
    env_file = work / "rotatetest.env"
    pending = env_file.with_name(env_file.name + ".rotate-pending")
    real_before = real_env_stamp()
    started = False

    def on_signal(signum: int, _frame: object) -> None:
        raise KeyboardInterrupt(f"signal {signum}")

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGHUP, on_signal)

    def dc(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run([*compose(project, env_file), *args], capture_output=True, text=True,  # noqa: S603
                              env=clean_env(project), check=check, timeout=300)

    def pending_for(text: str, c: dict[str, str]) -> str:
        with contextlib.redirect_stdout(io.StringIO()):  # build_pending narrates; keep this output clean
            return rot.build_pending(text, c, rotate_all=True)[0]

    def tool(*args: str, env_extra: dict[str, str] | None = None) -> tuple[int, str]:
        p = subprocess.run([sys.executable, "-I", str(TOOL), *args], capture_output=True, text=True,  # noqa: S603
                           env=clean_env(None, **(env_extra or {})), timeout=600)
        return p.returncode, p.stdout + p.stderr

    disposable = ["--disposable", project, "--env-file", str(env_file)]

    def cfg() -> dict[str, str]:
        return rot.parse_env(env_file.read_text())

    def logins(c: dict[str, str]) -> dict[str, str]:
        return {"owner": rot.tcp_login(port, c["REVENUEOS_OWNER_USER"], c[OWNER], c["REVENUEOS_DB"]),
                "app": rot.tcp_login(port, c["REVENUEOS_APP_USER"], c[APP], c["REVENUEOS_DB"]),
                "inspector": rot.tcp_login(port, rot.INSPECTOR_ROLE, c[INSP], c["REVENUEOS_TEST_DB"]),
                "relay": rot.tcp_login(port, rot.RELAY_ROLE, c[RELAY], c["REVENUEOS_DB"]),
                "purge": rot.tcp_login(port, rot.PURGE_ROLE, c[PURGE], c["REVENUEOS_DB"]),
                "monitor": rot.tcp_login(port, rot.MONITOR_ROLE, c[MONITOR], c["REVENUEOS_DB"]),
                "agent": rot.tcp_login(port, rot.AGENT_ROLE, c[AGENT], c["REVENUEOS_DB"])}

    all_ok = {"owner": "ok", "app": "ok", "inspector": "ok", "relay": "ok", "purge": "ok", "monitor": "ok",
              "agent": "ok"}

    def new_ok_old_refused(label: str, new: dict[str, str], old: dict[str, str]) -> None:
        got_new, got_old = logins(new), logins(old)
        r.check(all(v == "ok" for v in got_new.values()), f"{label}: every role logs in with the new values",
                str(got_new))
        changed = [k for k, key in (("owner", OWNER), ("app", APP), ("inspector", INSP), ("relay", RELAY),
                                    ("purge", PURGE), ("monitor", MONITOR), ("agent", AGENT)) if new[key] != old[key]]
        r.check(bool(changed) and all(got_old[k] == "auth-failed" for k in changed),
                f"{label}: replaced values refused for {', '.join(changed) or 'nothing'}", str(got_old))

    def hygiene(label: str, out: str) -> None:
        leaked = [v for v in r.secrets if v in out]
        r.check(not leaked and "SCRAM-SHA-256$" not in out, f"{label}: no password or verifier in the tool output",
                f"{len(leaked)} value(s) leaked" if leaked else "verifier text present")

    try:
        port = free_port()
        # ---- disposable env file, from .env.example (never infra/local/.env) ----------------------
        initial = {
            SU: "example-" + secrets.token_hex(10),                       # placeholder form example-*
            OWNER: secrets.token_hex(8),                                   # 16 chars: shorter than 24
            APP: repo_value(),                                             # occurs in this repository
            INSP: secrets.token_hex(8) + "-not-a-" + "secret",             # retired placeholder form
            RELAY: "example-" + secrets.token_hex(10),
            PURGE: secrets.token_hex(8),
            MONITOR: "example-" + secrets.token_hex(10),
            AGENT: secrets.token_hex(8),
        }
        expected_reason = {SU: "public placeholder form", OWNER: "shorter than 24 characters",
                           APP: "value occurs in this repository (git history or working tree)",
                           INSP: "public placeholder form", RELAY: "public placeholder form",
                           PURGE: "shorter than 24 characters", MONITOR: "public placeholder form",
                           AGENT: "shorter than 24 characters"}
        r.secrets.update(initial.values())
        text = EXAMPLE.read_text()
        for key, value in initial.items():
            placeholder = rot.parse_env(text)[key]
            text = text.replace(placeholder, value)
        text = re.sub(r"(?m)^REVENUEOS_GATE_PG_PORT=.*$", f"REVENUEOS_GATE_PG_PORT={port}", text)
        rot.write_private(env_file, text)
        say(f"disposable project {project}, 127.0.0.1:{port}, tmpfs data, env copy in {work} (from .env.example)")

        # ---- start the disposable cluster and add the inspector role (as the Q-61 (ADR-Q2) fixture would) --
        if dc("ps", "-aq").stdout.strip():
            raise Blocked(f"project {project} already has containers")
        started = True
        up = dc("up", "-d", "--wait", "--wait-timeout", "180", "postgres", check=False)
        if up.returncode != 0:
            raise Blocked(f"disposable postgres did not start: {up.stderr.strip()[-300:]}")
        c0 = cfg()
        sql = ("\\getenv insp_v ST_INSP_V\n\\getenv relay_v ST_RELAY_V\n\\getenv purge_v ST_PURGE_V\n"
               "\\getenv monitor_v ST_MONITOR_V\n\\getenv agent_v ST_AGENT_V\n"
               f"CREATE ROLE {rot.AGENT_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'agent_v';\n"
               f"CREATE ROLE {rot.MONITOR_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'monitor_v';\n"
               f"CREATE ROLE {rot.RELAY_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'relay_v';\n"
               f"CREATE ROLE {rot.PURGE_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'purge_v';\n"
               f"GRANT CONNECT ON DATABASE {c0['REVENUEOS_DB']} TO {rot.RELAY_ROLE}, {rot.PURGE_ROLE}, {rot.MONITOR_ROLE}, "
               f"{rot.AGENT_ROLE};\n"
               f"CREATE ROLE {rot.INSPECTOR_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'insp_v';\n"
               f"GRANT CONNECT ON DATABASE {c0['REVENUEOS_TEST_DB']} TO {rot.INSPECTOR_ROLE};\n")
        mk = subprocess.run([*compose(project, env_file), "exec", "-T", "-e", "ST_INSP_V",  # noqa: S603
                             "-e", "ST_RELAY_V", "-e", "ST_PURGE_V", "-e", "ST_MONITOR_V", "-e", "ST_AGENT_V", "postgres",
                             "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", c0["POSTGRES_SUPERUSER"],
                             "-d", "postgres"], input=sql, capture_output=True, text=True, timeout=120,
                            env=clean_env(project, ST_INSP_V=rot.scram_verifier(c0[INSP]),
                                          ST_RELAY_V=rot.scram_verifier(c0[RELAY]),
                                          ST_PURGE_V=rot.scram_verifier(c0[PURGE]),
                                          ST_MONITOR_V=rot.scram_verifier(c0[MONITOR]),
                                          ST_AGENT_V=rot.scram_verifier(c0[AGENT])))
        if mk.returncode != 0:
            raise Blocked("could not create the inspector, relay, purge, monitor and agent roles in the disposable cluster")
        r.check(logins(c0) == all_ok,
                "control: the original values log in before any rotation", str(logins(c0)))

        # ---- R: refusal guards ---------------------------------------------------------------------
        def variant(name: str, edit: Callable[[str], str]) -> Path:
            p = work / f"variant-{name}.env"
            rot.write_private(p, edit(env_file.read_text()))
            return p

        dev_port = variant("devport", lambda t: re.sub(r"(?m)^REVENUEOS_GATE_PG_PORT=.*$",
                                                       "REVENUEOS_GATE_PG_PORT=55432", t))
        other = free_port()
        wrong_port = variant("wrongport", lambda t: re.sub(r"(?m)^REVENUEOS_GATE_PG_PORT=.*$",
                                                           f"REVENUEOS_GATE_PG_PORT={other}", t))
        staging = variant("staging", lambda t: re.sub(r"(?m)^REVENUEOS_ENV=.*$", "REVENUEOS_ENV=staging", t))
        absent = f"revenueos-rotatetest-absent{secrets.token_hex(3)}"
        refusals: list[tuple[str, list[str], dict[str, str] | None, str]] = [
            ("CI=1", disposable, {"CI": "1"}, "refusing to run in CI"),
            ("GITHUB_ACTIONS=true", disposable, {"GITHUB_ACTIONS": "true"}, "refusing to run in CI"),
            ("--disposable revenueos-gate", ["--disposable", "revenueos-gate", "--env-file", str(env_file)], None,
             "never local or gate"),
            ("--disposable revenueos-local", ["--disposable", "revenueos-local", "--env-file", str(env_file)], None,
             "never local or gate"),
            ("--disposable malformed name", ["--disposable", "revenueos-rotatetest-X/../a", "--env-file",
                                             str(env_file)], None, "never local or gate"),
            ("--env-file without --disposable", ["--env-file", str(env_file)], None,
             "only valid with --disposable"),
            ("--disposable with infra/local/.env", ["--disposable", project, "--env-file", str(REAL_ENV)], None,
             "infra/local/.env" if REAL_ENV.is_file() else "needs --env-file"),
            ("project without a container", ["--disposable", absent, "--env-file", str(env_file)], None,
             "expected exactly one running postgres container"),
            ("dev port 55432", ["--disposable", project, "--env-file", str(dev_port)], None, "its own port"),
            ("port not the published one", ["--disposable", project, "--env-file", str(wrong_port)], None,
             "is not published on exactly"),
            ("REVENUEOS_ENV=staging", ["--disposable", project, "--env-file", str(staging)], None, "must be 'local'"),
        ]
        snap = {p: p.read_bytes() for p in (env_file, dev_port, wrong_port, staging)}
        for label, args, extra, reason in refusals:
            rc, out = tool(*args, env_extra=extra)
            unchanged = all(p.read_bytes() == b for p, b in snap.items()) and not any(
                p.with_name(p.name + ".rotate-pending").exists() for p in snap)
            r.check(rc == 2 and "refused:" in out and reason in out and unchanged,
                    f"R refusal: {label} -> exit 2, nothing changed",
                    f"exit {rc}, reason {'present' if reason in out else 'missing'}, files unchanged {unchanged}")
            hygiene(f"R {label}", out)
        r.check(logins(c0) == all_ok,
                "R: after every refusal the roles still accept the original values", str(logins(c0)))

        # ---- S + N: first run rotates exactly the stale values, with the right reason ---------------
        rc, out = tool(*disposable)
        c1 = cfg()
        r.secrets.update(c1[k] for k in rot.PW_KEYS)
        r.check(rc == 0 and f"{rot.PROG}: PASS" in out, "S run 1: exit 0, PASS", f"exit {rc}")
        for key in rot.PW_KEYS:
            r.check(f"{key}: stale ({expected_reason[key]}) -> new random value" in out,
                    f"S run 1: {key} detected stale ({expected_reason[key]})")
            r.check(c1[key] != c0[key] and len(c1[key]) == 48 and bool(rot.PW_OK.fullmatch(c1[key])),
                    f"S run 1: {key} replaced by a fresh 48-hex value")
        r.check("superuser=stored" in out and "inspector=stored" in out and "owner=stored" in out
                and "app=stored" in out and "relay=stored" in out and "purge=stored" in out
                and "monitor=stored" in out and "agent=stored" in out,
                "N run 1: all eight stored verifiers match the env file")
        body = env_file.read_text()
        r.check(not any(c0[k] in body for k in rot.PW_KEYS), "N run 1: no replaced value survives in the env file")
        r.check(all(f":{c1[k]}@" in body for k in (OWNER, APP, INSP, RELAY, PURGE, MONITOR, AGENT)),
                "N run 1: DSN lines re-derived with new values")
        r.check(stat.S_IMODE(env_file.stat().st_mode) == 0o600 and not pending.exists(),
                "H run 1: env file mode 600, no pending file left")
        new_ok_old_refused("N run 1", c1, c0)
        hygiene("H run 1", out)

        # ---- I: idempotency ------------------------------------------------------------------------
        before = env_file.read_bytes()
        rc, out = tool(*disposable)
        r.check(rc == 0 and all(f"{k}: fresh, kept" in out for k in rot.PW_KEYS)
                and "0 password(s) rotated" in out and env_file.read_bytes() == before,
                "I run 2: all eight fresh and kept, 0 rotated, env file byte-identical, PASS", f"exit {rc}")
        r.check(logins(c1) == all_ok, "I run 2: values still log in")
        hygiene("H run 2", out)
        rc, out = tool(*disposable, "--all")
        c2 = cfg()
        r.secrets.update(c2[k] for k in rot.PW_KEYS)
        r.check(rc == 0 and all(f"{k}: stale (--all)" in out for k in rot.PW_KEYS)
                and all(c2[k] != c1[k] for k in rot.PW_KEYS), "I run 3 (--all): all eight rotated, PASS", f"exit {rc}")
        new_ok_old_refused("N run 3 (--all)", c2, c1)
        hygiene("H run 3", out)

        # ---- C: crash-resume -----------------------------------------------------------------------
        # C1: crash after the pending file was written, BEFORE the database change; lax mode on it.
        text2 = env_file.read_text()
        p_text = pending_for(text2, c2)
        pending.write_text(p_text)
        os.chmod(pending, 0o644)
        c3 = rot.parse_env(p_text)
        r.secrets.update(c3[k] for k in rot.PW_KEYS)
        rc, out = tool(*disposable)
        r.check(rc == 0 and "resuming an interrupted rotation" in out and "(8 value(s) differ)" in out
                and "permissions tightened to 600" in out and env_file.read_text() == p_text and not pending.exists(),
                "C1 resume (pending written, database unchanged, mode 644): converged to the pending values",
                f"exit {rc}")
        new_ok_old_refused("C1", c3, c2)
        hygiene("H C1", out)
        # C2: crash AFTER the database change, before the rename (the window the pending file exists for).
        p_text = pending_for(env_file.read_text(), c3)
        rot.write_private(pending, p_text)
        c4 = rot.parse_env(p_text)
        r.secrets.update(c4[k] for k in rot.PW_KEYS)
        stored = rot.apply_to_cluster(rot.Target(project, env_file, disposable=True), c4)
        r.check(all(stored.values()) and len(stored) == 8, "C2 setup: database already holds the pending values")
        r.check(all(v == "auth-failed" for v in logins(c3).values()),
                "C2 setup: the env file's (not yet replaced) values no longer log in: a real half-done state")
        rc, out = tool(*disposable)
        r.check(rc == 0 and "resuming an interrupted rotation" in out and env_file.read_text() == p_text
                and not pending.exists(), "C2 resume (database changed, rename lost): converged, PASS", f"exit {rc}")
        new_ok_old_refused("C2", c4, c3)
        hygiene("H C2", out)
        # C3: an invalid pending file is refused before the database is touched.
        bad = re.sub(r"(?m)^REVENUEOS_APP_PASSWORD=.*$", "REVENUEOS_APP_PASSWORD=" + "x" * 5, env_file.read_text())
        rot.write_private(pending, bad)
        before = env_file.read_bytes()
        rc, out = tool(*disposable)
        r.check(rc == 2 and "refused:" in out and env_file.read_bytes() == before and pending.exists()
                and logins(c4) == all_ok,
                "C3 invalid pending file: refused (exit 2), env file and roles unchanged", f"exit {rc}")
        pending.unlink()

        # ---- M: an env file from before S02 (no relay, purge, monitor and agent line at all) ------------------------
        before_s02 = re.sub(r"(?m)^REVENUEOS_(RELAY|PURGE|MONITOR|AGENT)_(PASSWORD|DATABASE_URL)=.*\n", "", env_file.read_text())
        rot.write_private(env_file, before_s02)
        rc, out = tool(*disposable)
        c5 = cfg()
        r.secrets.update(c5[k] for k in rot.PW_KEYS if k in c5)
        r.check(rc == 0 and all(f"{k}: stale (no value in the env file)" in out for k in rot.LATER_PW_KEYS)
                and all(len(c5.get(k, "")) == 48 for k in rot.LATER_PW_KEYS)
                and all(c5[k] == c4[k] for k in (SU, OWNER, APP, INSP)) and "4 password(s) rotated" in out,
                "M run without the S02, S03 and S04 lines: all four added, the other four kept, PASS", f"exit {rc}")
        r.check(logins(c5) == all_ok, "M: every role logs in, the four new ones with the added values", str(logins(c5)))
        hygiene("H M", out)

        # M2 and M3: an env file from before S03 lacks the monitor and agent lines, one from before S04 only the agent's.
        have = c5
        for label, stage, missing in (("M2", "S03", (MONITOR, AGENT)), ("M3", "S04", (AGENT,))):
            names = "|".join(k.split("_")[1] for k in missing)
            older = re.sub(rf"(?m)^REVENUEOS_({names})_(PASSWORD|DATABASE_URL)=.*\n", "", env_file.read_text())
            rot.write_private(env_file, older)
            rc, out = tool(*disposable)
            now = cfg()
            r.secrets.update(now[k] for k in rot.PW_KEYS if k in now)
            r.check(rc == 0 and all(f"{k}: stale (no value in the env file)" in out and len(now.get(k, "")) == 48
                                    for k in missing)
                    and all(now[k] == have[k] for k in rot.PW_KEYS if k not in missing)
                    and f"{len(missing)} password(s) rotated" in out,
                    f"{label} run with a file from before {stage}: {len(missing)} added, the others kept, PASS", f"exit {rc}")
            r.check(logins(now) == all_ok, f"{label}: every role logs in, the new ones with the added values", str(logins(now)))
            hygiene(f"H {label}", out)
            have = now

        # ---- H: server log --------------------------------------------------------------------------
        log = dc("logs", "--no-color", "--no-log-prefix", "postgres").stdout
        leaked = [v for v in r.secrets if v in log]
        r.check(not leaked and "SCRAM-SHA-256$" not in log,
                f"H server log ({len(log.splitlines())} lines): no password or verifier", f"{len(leaked)} leaked")
        r.check(stat.S_IMODE(env_file.stat().st_mode) == 0o600, "H final: env file mode 600")
    except Blocked as exc:
        say(f"BLOCKED: {exc}")
        return 2
    except KeyboardInterrupt as exc:
        say(f"interrupted ({exc}); cleaning up")
        r.failed.append("interrupted")
    finally:
        if started:
            down = dc("down", "--remove-orphans", check=False)  # tmpfs: data is discarded; no -v, no volume removed
            left = subprocess.run(["docker", "ps", "-aq", "--filter",  # noqa: S603,S607
                                   f"label=com.docker.compose.project={project}"],
                                  capture_output=True, text=True).stdout.split()
            if down.returncode != 0 or left:
                r.failed.append("cleanup")
                say(f"FAIL  cleanup: compose down exit {down.returncode}, {len(left)} container(s) left")
            else:
                say(f"cleanup: project {project} removed (compose down, tmpfs data discarded, no volume touched)")
        for f in work.glob("*"):  # overwrite, then delete, the env copies (they held the test values)
            if f.is_file():
                f.write_bytes(b"\0" * f.stat().st_size)
        shutil.rmtree(work, ignore_errors=True)
        same = real_env_stamp() == real_before
        if not same:
            r.failed.append("infra/local/.env changed")
        say("infra/local/.env: " + ("untouched (inode, mtime and size unchanged; never read)" if same else
                                    "CHANGED during the run. This test never writes it; was a real rotation running?"))
    if r.failed:
        say(f"FAIL ({len(r.failed)} failed, {r.passed} passed): {'; '.join(r.failed)}")
        return 1
    say(f"PASS ({r.passed} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
