"""Rotate the LOCAL stack's role passwords (owner ruling Q-83 (ADR 1), S01-ratified §8.4; SR-04).

Entry point: ``infra/local/rotate-local-passwords.sh`` (``make rotate-local-passwords``). Run with the
root venv's interpreter (``.venv/bin/python -I``): the TCP verification uses psycopg.

What it does, in order (exit 0 only if every step passed):
  1. Refuses unless the target is the LOCAL compose project (``revenueos-local``: base compose file,
     ``infra/local/.env``, the named volume ``revenueos_local_pgdata``, 127.0.0.1 port binding, the
     pinned image) -- or, for tests only, ``--disposable revenueos-rotatetest-*`` with a separate env
     file and the tmpfs gate override. Refuses in CI, on the gate project and on any other project.
  2. Finds STALE passwords in the env file: POSTGRES_SUPERUSER_PASSWORD, REVENUEOS_OWNER_PASSWORD,
     REVENUEOS_APP_PASSWORD, REVENUEOS_INSPECTOR_PASSWORD, the two S02 passwords
     REVENUEOS_RELAY_PASSWORD and REVENUEOS_PURGE_PASSWORD, the S03 password
     REVENUEOS_MONITOR_PASSWORD, and the S04 password REVENUEOS_AGENT_PASSWORD. An older env file
     has no line for some of the last four; the tool
     then adds the missing lines with random values. Stale = a public placeholder form
     (``example-*``, ``*not-a-secret*``), shorter than 24 characters, or present anywhere in this
     repository's git history or working tree (``git grep -F -f`` over every commit; the value is
     passed in a mode-600 pattern file, never on a command line). ``--all`` rotates every one.
  3. Writes ``<env>.rotate-pending`` (mode 600): stale values replaced by ``secrets.token_hex(24)``
     and every ``*_DATABASE_URL`` line re-derived for its role. A pending file left by an
     interrupted run is reused, so a crash between the database change and the rename converges.
  4. Applies the env file's values to the roles in ONE transaction as the superuser over the
     container's Unix socket (Q-61 (ADR-Q2) operator path): ``docker compose exec -T -e ROT_* postgres``
     + ``psql`` (no ``-h``) + ``\\getenv``. Only SCRAM-SHA-256 verifiers computed here are sent, so
     no plaintext password reaches the server, its logs, ``pg_stat_activity``, or any argv. The
     inspector, relay, purge, monitor and agent roles are updated only if they exist (created by the
     Q-61 fixture and by infra/local/s02-operator.sh, s03-operator.sh and s04-operator.sh, never here).
  5. Renames the pending file over the env file (atomic, mode 600).
  6. Verifies over TCP (127.0.0.1:<published port>) that the owner, app and (if present) inspector,
     relay, purge, monitor and agent roles log in with the new values and NOT with the replaced ones. Prints only ok/FAIL. The
     superuser is never tried over TCP (A-13, S01-SEC-19); its stored verifier is compared instead.
Idempotent: a re-run rotates nothing that is already fresh and re-converges the roles to the file.
Never prints a password, a verifier or a DSN.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_DIR = ROOT / "infra" / "local"
BASE_COMPOSE = LOCAL_DIR / "docker-compose.yml"
GATE_COMPOSE = LOCAL_DIR / "docker-compose.gate.yml"
LOCAL_ENV = LOCAL_DIR / ".env"
LOCAL_PROJECT = "revenueos-local"
LOCAL_VOLUME = "revenueos_local_pgdata"
DISPOSABLE_PROJECT = re.compile(r"^revenueos-rotatetest-[a-z0-9]{1,32}$")
PGDATA = "/var/lib/postgresql/data"
INSPECTOR_ROLE = "revenueos_qa_inspector"
RELAY_ROLE = "revenueos_relay"
PURGE_ROLE = "revenueos_purge"
MONITOR_ROLE = "revenueos_monitor"
AGENT_ROLE = "revenueos_agent"
# Added if the env file has no line for them (S02: relay and purge; S03: monitor; S04: agent).
LATER_PW_KEYS = ("REVENUEOS_RELAY_PASSWORD", "REVENUEOS_PURGE_PASSWORD", "REVENUEOS_MONITOR_PASSWORD",
                 "REVENUEOS_AGENT_PASSWORD")
PW_KEYS = ("POSTGRES_SUPERUSER_PASSWORD", "REVENUEOS_OWNER_PASSWORD", "REVENUEOS_APP_PASSWORD",
           "REVENUEOS_INSPECTOR_PASSWORD", *LATER_PW_KEYS)
IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
# Accepted by run-with-env.sh (^[A-Za-z0-9._~-]{12,128}$) AND the Q-61 (ADR-Q2) fixture (^[A-Za-z0-9._-]{12,128}$).
PW_OK = re.compile(r"^[A-Za-z0-9._-]{12,128}$")
URL_LINE = re.compile(r"^(?P<key>[A-Z][A-Z0-9_]*DATABASE_URL)=(?P<scheme>postgres(?:ql)?://)"
                      r"(?P<user>[^:/@\s]+):(?P<pw>[^@\s]*)@(?P<rest>\S+)$")
SCRAM_ITERATIONS = 4096


class Refused(Exception):
    """A safety refusal or failed precondition: exit 2, nothing changed."""


PROG = "rotate-local-passwords"


def say(msg: str) -> None:
    print(f"{PROG}: {msg}", flush=True)


# ---- env file ------------------------------------------------------------------------------------
def parse_env(text: str) -> dict[str, str]:
    cfg: dict[str, str] = {}
    for line in text.splitlines():
        if re.match(r"^\s*(#|$)", line):
            continue
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if not m:
            raise Refused("unparseable line in the env file (expected KEY=VALUE)")
        cfg[m[1]] = m[2]
    return cfg


def check_env_file(path: Path) -> None:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"{path} is not a regular file")
    if st.st_uid != os.getuid():
        raise Refused(f"{path} is not owned by the current user")
    if st.st_mode & 0o077:
        os.chmod(path, 0o600)
        say(f"{path.name}: permissions tightened to 600")


def role_key_map(cfg: dict[str, str]) -> dict[str, str]:
    """role name -> password key"""
    return {cfg["POSTGRES_SUPERUSER"]: "POSTGRES_SUPERUSER_PASSWORD",
            cfg["REVENUEOS_OWNER_USER"]: "REVENUEOS_OWNER_PASSWORD",
            cfg["REVENUEOS_APP_USER"]: "REVENUEOS_APP_PASSWORD",
            INSPECTOR_ROLE: "REVENUEOS_INSPECTOR_PASSWORD",
            RELAY_ROLE: "REVENUEOS_RELAY_PASSWORD",
            PURGE_ROLE: "REVENUEOS_PURGE_PASSWORD",
            MONITOR_ROLE: "REVENUEOS_MONITOR_PASSWORD",
            AGENT_ROLE: "REVENUEOS_AGENT_PASSWORD"}


def in_repository(value: str) -> bool:
    """True if `value` occurs in any commit of any ref, or in a tracked/untracked-not-ignored file."""
    with tempfile.TemporaryDirectory() as td:
        pat = Path(td) / "pattern"
        pat.write_text(value + "\n")
        os.chmod(pat, 0o600)
        git = ["git", "-C", str(ROOT)]
        # S603/S607 (all subprocess calls in this file): fixed argv lists of local tools (git, docker); no shell,
        # no value from the env file in argv (passwords go via a 600 pattern file or the process environment).
        revs = subprocess.run(  # noqa: S603
            [*git, "rev-list", "--all"], capture_output=True, text=True, check=True
        ).stdout.split()
        checks = [[*git, "grep", "-q", "-I", "-F", "-f", str(pat), "--untracked"]]
        for i in range(0, len(revs), 200):
            checks.append([*git, "grep", "-q", "-I", "-F", "-f", str(pat), *revs[i:i + 200], "--"])
        for cmd in checks:
            r = subprocess.run(cmd, capture_output=True)  # noqa: S603
            if r.returncode == 0:
                return True
            if r.returncode != 1:
                raise Refused("git grep failed while checking the repository for reused values")
    return False


def stale_reason(value: str) -> str | None:
    if not value:
        return "no value in the env file"
    if value.startswith("example-") or "not-a-secret" in value:
        return "public placeholder form"
    if len(value) < 24:
        return "shorter than 24 characters"
    if in_repository(value):
        return "value occurs in this repository (git history or working tree)"
    return None


def build_pending(env_text: str, cfg: dict[str, str], rotate_all: bool) -> tuple[str, list[str]]:
    new = dict(cfg)
    rotated: list[str] = []
    for key in PW_KEYS:
        reason = "--all" if rotate_all else stale_reason(cfg[key])
        if reason:
            new[key] = secrets.token_hex(24)
            rotated.append(key)
            say(f"{key}: stale ({reason}) -> new random value")
        else:
            say(f"{key}: fresh, kept")
    roles = role_key_map(new)
    out: list[str] = []
    for line in env_text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if m and m[1] in PW_KEYS:
            line = f"{m[1]}={new[m[1]]}"
        else:
            u = URL_LINE.match(line)
            if u and u["user"] in roles:
                line = f"{u['key']}={u['scheme']}{u['user']}:{new[roles[u['user']]]}@{u['rest']}"
            elif u:
                raise Refused(f"{u['key']}: user is not one of the env file's roles; refusing to guess")
        out.append(line)
    present = parse_env(env_text)
    out += [f"{key}={new[key]}" for key in LATER_PW_KEYS if key not in present]
    text = "\n".join(out) + "\n"
    for key in rotated:  # no replaced value may survive anywhere in the new file
        if cfg[key] and cfg[key] in text:
            raise Refused(f"a replaced value of {key} would remain in the new env file")
    return text, rotated


def write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(path, 0o600)


# ---- SCRAM verifier (RFC 5802 / RFC 7677; PostgreSQL rolpassword format) -------------------------
def scram_verifier(password: str) -> str:
    if not password.isascii():  # SASLprep is the identity for printable ASCII
        raise Refused("password is not ASCII")
    salt = secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, SCRAM_ITERATIONS)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    salt_b64, stored_b64, server_b64 = (base64.b64encode(b).decode() for b in (salt, stored_key, server_key))
    return f"SCRAM-SHA-256${SCRAM_ITERATIONS}:{salt_b64}${stored_b64}:{server_b64}"


# ---- target -------------------------------------------------------------------------------------
class Target:
    def __init__(self, project: str, env_file: Path, disposable: bool) -> None:
        self.project, self.env_file, self.disposable = project, env_file, disposable
        files = [BASE_COMPOSE] + ([GATE_COMPOSE] if disposable else [])
        self.compose = ["docker", "compose", "-p", project]
        for f in files:
            self.compose += ["-f", str(f)]
        self.compose += ["--env-file", str(env_file)]

    def env(self) -> dict[str, str]:
        e = {k: v for k, v in os.environ.items()
             if not re.search(r"(PASSWORD|DATABASE_URL)$|^POSTGRES_|^PG(USER|HOST|PASSWORD)$|^ROT_", k)}
        e["COMPOSE_PROJECT_NAME"] = self.project
        return e

    def verify(self, cfg: dict[str, str]) -> int:
        """Refuse unless the running container is exactly the expected compose service; return host port."""
        port_key = "REVENUEOS_GATE_PG_PORT" if self.disposable else "POSTGRES_HOST_PORT"
        port = cfg.get(port_key, "")
        if not re.fullmatch(r"\d{4,5}", port):
            raise Refused(f"{port_key} missing or not numeric in the env file")
        if self.disposable and port in (cfg.get("POSTGRES_HOST_PORT"), "55432", "25433"):
            raise Refused("a disposable project must use its own port (not the dev 55432 or gate 25433 port)")
        ids = subprocess.run([*self.compose, "ps", "-q", "postgres"], capture_output=True, text=True,  # noqa: S603
                             env=self.env()).stdout.split()
        if len(ids) != 1:
            raise Refused(f"expected exactly one running postgres container in project {self.project}, found {len(ids)}")
        info = json.loads(subprocess.run(["docker", "inspect", ids[0]], capture_output=True, text=True,  # noqa: S603,S607
                                         check=True).stdout)[0]
        labels = info["Config"]["Labels"] or {}
        if labels.get("com.docker.compose.project") != self.project or labels.get("com.docker.compose.service") != "postgres":
            raise Refused("container labels do not name the expected compose project/service")
        if not info["State"]["Running"]:
            raise Refused("the postgres container is not running")
        pinned = re.search(r"^\s*image:\s*(\S*postgres\S*@sha256:[0-9a-f]{64})\s*$", BASE_COMPOSE.read_text(), re.M)
        if not pinned or info["Config"]["Image"] != pinned[1]:
            raise Refused("the container does not run the digest-pinned image from docker-compose.yml")
        binds = (info["NetworkSettings"]["Ports"] or {}).get("5432/tcp") or []
        if [(b["HostIp"], b["HostPort"]) for b in binds] != [("127.0.0.1", port)]:
            raise Refused(f"postgres is not published on exactly 127.0.0.1:{port}")
        data_mounts = [m for m in info["Mounts"] if m["Destination"] == PGDATA]
        tmpfs = (info["HostConfig"].get("Tmpfs") or {})
        if self.disposable:
            if data_mounts or PGDATA not in tmpfs:
                raise Refused("a disposable target must keep its data on tmpfs (gate override)")
        elif len(data_mounts) != 1 or data_mounts[0]["Type"] != "volume" or data_mounts[0]["Name"] != LOCAL_VOLUME:
            raise Refused(f"the local target must mount the named volume {LOCAL_VOLUME} at {PGDATA}")
        say(f"target: compose project {self.project}, container {info['Name'].lstrip('/')}, 127.0.0.1:{port}, "
            + ("tmpfs data (disposable)" if self.disposable else f"volume {LOCAL_VOLUME}"))
        return int(port)


APPLY_SH = r"""
set -euo pipefail
[[ -z "${PGHOST:-}" ]] || { echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; }
[[ "$POSTGRES_USER" == "$ROT_SU_ROLE" ]] || { echo "refusing: container superuser differs from the env file" >&2; exit 1; }
psql -X -q -A -t -F '|' -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv su ROT_SU_ROLE
\getenv owner ROT_OWNER_ROLE
\getenv app ROT_APP_ROLE
\getenv insp ROT_INSP_ROLE
\getenv relay ROT_RELAY_ROLE
\getenv purge ROT_PURGE_ROLE
\getenv monitor ROT_MONITOR_ROLE
\getenv agent ROT_AGENT_ROLE
\getenv su_v ROT_SU_V
\getenv owner_v ROT_OWNER_V
\getenv app_v ROT_APP_V
\getenv insp_v ROT_INSP_V
\getenv relay_v ROT_RELAY_V
\getenv purge_v ROT_PURGE_V
\getenv monitor_v ROT_MONITOR_V
\getenv agent_v ROT_AGENT_V
BEGIN;
SELECT 1 / (count(*) = 3)::int FROM pg_roles WHERE rolname IN (:'su', :'owner', :'app') \g /dev/null
ALTER ROLE :"su" PASSWORD :'su_v';
ALTER ROLE :"owner" PASSWORD :'owner_v';
ALTER ROLE :"app" PASSWORD :'app_v';
SELECT format('ALTER ROLE %I PASSWORD %L', v.role, v.verifier)
  FROM (VALUES (:'insp', :'insp_v'), (:'relay', :'relay_v'), (:'purge', :'purge_v'),
               (:'monitor', :'monitor_v'), (:'agent', :'agent_v')) AS v (role, verifier)
 WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v.role) \gexec
COMMIT;
SELECT rolname,
       CASE rolname WHEN :'su' THEN 'superuser' WHEN :'owner' THEN 'owner' WHEN :'app' THEN 'app'
                    WHEN :'relay' THEN 'relay' WHEN :'purge' THEN 'purge'
                    WHEN :'monitor' THEN 'monitor' WHEN :'agent' THEN 'agent' ELSE 'inspector' END,
       rolpassword = CASE rolname WHEN :'su' THEN :'su_v' WHEN :'owner' THEN :'owner_v'
                                  WHEN :'app' THEN :'app_v' WHEN :'relay' THEN :'relay_v'
                                  WHEN :'purge' THEN :'purge_v' WHEN :'monitor' THEN :'monitor_v'
                                  WHEN :'agent' THEN :'agent_v' ELSE :'insp_v' END
  FROM pg_authid WHERE rolname IN (:'su', :'owner', :'app', :'insp', :'relay', :'purge', :'monitor', :'agent')
 ORDER BY 2;
SQL
"""


def apply_to_cluster(t: Target, cfg: dict[str, str]) -> dict[str, bool]:
    env = t.env()
    env.update(ROT_SU_ROLE=cfg["POSTGRES_SUPERUSER"], ROT_OWNER_ROLE=cfg["REVENUEOS_OWNER_USER"],
               ROT_APP_ROLE=cfg["REVENUEOS_APP_USER"], ROT_INSP_ROLE=INSPECTOR_ROLE,
               ROT_RELAY_ROLE=RELAY_ROLE, ROT_PURGE_ROLE=PURGE_ROLE, ROT_MONITOR_ROLE=MONITOR_ROLE,
               ROT_AGENT_ROLE=AGENT_ROLE,
               ROT_SU_V=scram_verifier(cfg["POSTGRES_SUPERUSER_PASSWORD"]),
               ROT_OWNER_V=scram_verifier(cfg["REVENUEOS_OWNER_PASSWORD"]),
               ROT_APP_V=scram_verifier(cfg["REVENUEOS_APP_PASSWORD"]),
               ROT_INSP_V=scram_verifier(cfg["REVENUEOS_INSPECTOR_PASSWORD"]),
               ROT_RELAY_V=scram_verifier(cfg["REVENUEOS_RELAY_PASSWORD"]),
               ROT_PURGE_V=scram_verifier(cfg["REVENUEOS_PURGE_PASSWORD"]),
               ROT_MONITOR_V=scram_verifier(cfg["REVENUEOS_MONITOR_PASSWORD"]),
               ROT_AGENT_V=scram_verifier(cfg["REVENUEOS_AGENT_PASSWORD"]))
    names = ["ROT_SU_ROLE", "ROT_OWNER_ROLE", "ROT_APP_ROLE", "ROT_INSP_ROLE", "ROT_RELAY_ROLE", "ROT_PURGE_ROLE",
             "ROT_MONITOR_ROLE", "ROT_AGENT_ROLE",
             "ROT_SU_V", "ROT_OWNER_V", "ROT_APP_V", "ROT_INSP_V", "ROT_RELAY_V", "ROT_PURGE_V", "ROT_MONITOR_V",
             "ROT_AGENT_V"]
    cmd = [*t.compose, "exec", "-T"]
    for n in names:
        cmd += ["-e", n]  # name only: the value is taken from this process's environment, never argv
    cmd += ["postgres", "bash", "-s"]
    r = subprocess.run(cmd, input=APPLY_SH, capture_output=True, text=True, env=env)  # noqa: S603
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        raise RuntimeError("applying the passwords failed; the transaction was rolled back, the env file is unchanged")
    stored: dict[str, bool] = {}
    for line in r.stdout.strip().splitlines():
        _name, label, match = line.split("|")
        stored[label] = match == "t"
    return stored


def tcp_login(port: int, user: str, pw: str, dbname: str) -> str:
    import psycopg  # root .venv (make bootstrap)

    try:
        with psycopg.connect(host="127.0.0.1", port=port, user=user, password=pw, dbname=dbname,
                             connect_timeout=5, sslmode="disable", application_name="revenueos-rotate-verify") as c:
            got = c.execute("SELECT current_user").fetchone()
            return "ok" if got and got[0] == user else "wrong-user"
    except psycopg.OperationalError as exc:
        return "auth-failed" if "password authentication failed" in str(exc) else "error"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rotate the local stack's role passwords (see module docstring).")
    ap.add_argument("--all", action="store_true", help="rotate every password, stale or not")
    ap.add_argument("--disposable", metavar="PROJECT", help="TESTS ONLY: a revenueos-rotatetest-* tmpfs project")
    ap.add_argument("--env-file", type=Path, help="with --disposable: that project's env file (never infra/local/.env)")
    a = ap.parse_args(argv)
    try:
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            raise Refused("refusing to run in CI (local developer stack only)")
        if a.disposable is None:
            if a.env_file is not None:
                raise Refused("--env-file is only valid with --disposable; the local target is always infra/local/.env")
            target = Target(LOCAL_PROJECT, LOCAL_ENV, disposable=False)
        else:
            if not DISPOSABLE_PROJECT.fullmatch(a.disposable):
                raise Refused("--disposable must name a revenueos-rotatetest-<a-z0-9> project (never local or gate)")
            if a.env_file is None or not a.env_file.is_file():
                raise Refused("--disposable needs --env-file pointing at that project's own env file")
            if a.env_file.resolve() == LOCAL_ENV.resolve():
                raise Refused("--disposable must not use infra/local/.env")
            target = Target(a.disposable, a.env_file.resolve(), disposable=True)
        env_file = target.env_file
        if not env_file.is_file():
            raise Refused(f"missing {env_file}; create it with: cp infra/local/.env.example infra/local/.env")
        check_env_file(env_file)
        env_text = env_file.read_text()
        cfg = parse_env(env_text)
        for k in LATER_PW_KEYS:
            cfg.setdefault(k, "")
        for k in ("REVENUEOS_ENV", "POSTGRES_SUPERUSER", "REVENUEOS_OWNER_USER", "REVENUEOS_APP_USER",
                  "REVENUEOS_DB", "REVENUEOS_TEST_DB", *(k for k in PW_KEYS if k not in LATER_PW_KEYS)):
            if not cfg.get(k):
                raise Refused(f"{k} is not set in the env file")
        if cfg["REVENUEOS_ENV"] != "local":
            raise Refused("REVENUEOS_ENV in the env file must be 'local'")
        for k in ("POSTGRES_SUPERUSER", "REVENUEOS_OWNER_USER", "REVENUEOS_APP_USER", "REVENUEOS_DB", "REVENUEOS_TEST_DB"):
            if not IDENT.fullmatch(cfg[k]):
                raise Refused(f"{k} is not a safe identifier")
        if len(role_key_map(cfg)) != len(PW_KEYS):
            raise Refused("superuser, owner, app, inspector, relay, purge, monitor and agent must be eight different roles")
        port = target.verify(cfg)

        pending = env_file.with_name(env_file.name + ".rotate-pending")
        if pending.exists():
            check_env_file(pending)
            new_text = pending.read_text()
            new_cfg = parse_env(new_text)
            rotated = [k for k in PW_KEYS if new_cfg.get(k) != cfg[k]]
            say(f"resuming an interrupted rotation from {pending.name} ({len(rotated)} value(s) differ)")
        else:
            new_text, rotated = build_pending(env_text, cfg, a.all)
            new_cfg = parse_env(new_text)
            write_private(pending, new_text)
        for k in PW_KEYS:
            if not PW_OK.fullmatch(new_cfg.get(k, "")):
                raise Refused(f"{k} must match {PW_OK.pattern}")

        stored = apply_to_cluster(target, new_cfg)
        say("roles updated in one transaction over the container Unix socket (SCRAM verifiers only): "
            + ", ".join(f"{k}={'stored' if v else 'MISMATCH'}" for k, v in stored.items())
            + "".join(f"; {name} role absent (not provisioned), skipped"
                      for name in ("inspector", "relay", "purge", "monitor", "agent") if name not in stored))
        os.replace(pending, env_file)
        os.chmod(env_file, 0o600)
        say(f"{env_file.name}: {len(rotated)} password(s) rotated, DSN lines re-derived, mode 600")

        old = cfg
        checks = [("owner", new_cfg["REVENUEOS_OWNER_USER"], "REVENUEOS_OWNER_PASSWORD", new_cfg["REVENUEOS_DB"]),
                  ("app", new_cfg["REVENUEOS_APP_USER"], "REVENUEOS_APP_PASSWORD", new_cfg["REVENUEOS_DB"])]
        if "inspector" in stored:
            checks.append(("inspector", INSPECTOR_ROLE, "REVENUEOS_INSPECTOR_PASSWORD", new_cfg["REVENUEOS_TEST_DB"]))
        if "relay" in stored:
            checks.append(("relay", RELAY_ROLE, "REVENUEOS_RELAY_PASSWORD", new_cfg["REVENUEOS_DB"]))
        if "purge" in stored:
            checks.append(("purge", PURGE_ROLE, "REVENUEOS_PURGE_PASSWORD", new_cfg["REVENUEOS_DB"]))
        if "monitor" in stored:
            checks.append(("monitor", MONITOR_ROLE, "REVENUEOS_MONITOR_PASSWORD", new_cfg["REVENUEOS_DB"]))
        if "agent" in stored:
            checks.append(("agent", AGENT_ROLE, "REVENUEOS_AGENT_PASSWORD", new_cfg["REVENUEOS_DB"]))
        failed = [k for k, v in stored.items() if not v]
        for label, user, key, db in checks:
            res_new = tcp_login(port, user, new_cfg[key], db)
            ok_new = res_new == "ok"
            line = f"verify {label:9s} TCP login with new value: {'ok' if ok_new else 'FAIL (' + res_new + ')'}"
            if old[key] and old[key] != new_cfg[key]:
                res_old = tcp_login(port, user, old[key], db)
                ok_old = res_old == "auth-failed"
                line += f"; with replaced value: {'refused (ok)' if ok_old else 'FAIL (' + res_old + ')'}"
            else:
                ok_old = True
                line += "; no replaced value to try"
            say(line)
            if not (ok_new and ok_old):
                failed.append(label)
        say("verify superuser: stored verifier "
            + ("matches the env file (not tried over TCP: A-13 / S01-SEC-19)" if stored.get("superuser") else "MISMATCH"))
        if not a.disposable and "POSTGRES_SUPERUSER_PASSWORD" in rotated:
            say("note: the running container's init-only environment still holds the previous values "
                "(unused for authentication); the next 'make up' recreates it from the new env file")
        if failed:
            say(f"FAIL: {', '.join(failed)}")
            return 1
        say("PASS")
        return 0
    except Refused as exc:
        print(f"{PROG}: refused: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"{PROG}: FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
