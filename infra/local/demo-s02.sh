#!/usr/bin/env bash
# Revenue OS - S02 one-command demo for the owner: pause, resume, cancel, the event list, the audit record
# and the relay. Same style as demo-s01.sh, but on a THROWAWAY stack of its own, because step 8 is a crash
# test: those never run on the shared local, gate or fi stacks (S02_SECURITY_TEST_LIST.md section 3.2 rule 5).
#
#   make demo-s02                     # == infra/local/demo-s02.sh
#
# Stack    compose project `revenueos-demo-s02` (docker-compose.yml + docker-compose.gate.yml: pinned images, data
#          in memory, connection log): PostgreSQL, and since S03 a Temporal dev server, to which the relay delivers.
#          No worker runs, so nothing works on a goal. Random free 127.0.0.1 ports that no other stack uses,
#          synthetic tenants.
#          All passwords are generated for this run. infra/local/.env is not needed; if it is there, only its
#          port numbers are read, to stay away from them. A running local stack and its volume are not touched.
# Setup    blank PostgreSQL and Temporal -> operator steps (relay, purge, monitor and agent roles) -> migrate -> operator steps ->
#          seed -> read-only inspector -> API (`revenueos-api`, app role only).
# Steps    1-9, the Python part below. Commands go through the real API over HTTP. Events are delivered by the
#          real `revenueos-relay --once`. Rows are read as the read-only inspector. No step is the superuser.
#          Step 8 uses the relay's built-in, test-profile-only kill point `relay_kill_after_deliver`, and
#          REVENUEOS_RELAY_TEST_LEASE_MS so that the wait is 2 s and not 60 s. The run after it has neither.
# After    the operator check `s02-operator.sh check-events` (an operator step over the container socket, with
#          its SR-12 window), then the S01-SEC-19 superuser audit, then ALWAYS the clean-up (also after a
#          failed start, a failed check or Ctrl-C). There is no KEEP option.
#
# Two processes. The outer one only waits, obeys Ctrl-C and cleans up. The demo itself is this script started again
# with the argument `body`, in a session of its own, which the outer one stops as a whole. In one process an
# interrupt could be lost: bash mishandles a trap that fires inside $(...) (SR-107).
# A third one, the guard (argument `guard`), does nothing until the outer one is killed the hard way (kill -9). Then the
# kernel ends the body too, and the guard cleans up and prints the result line (SR-114). If all of them are cut off at
# once (a power cut), the next start removes what is left.
#
# Every expected value is written by hand in this file. None is computed from an answer.
# While its project exists, it removes only a stack that is provably left over from an earlier run in this folder (see
# stack_is_ours) and says so. Any other one is left alone and it refuses to start (exit 2).
#
# Exit codes: 0 PASS; 1 FAIL (a setup step, a check, the operator check, the audit or the clean-up);
#             2 prerequisite missing.
# Outputs (git-ignored): build/demo-s02/*. No secret is printed. The generated passwords are in stack.env there
# (mode 600), which the clean-up deletes. Tokens live only in the environment of the Python part.
set -euo pipefail

MODE="${1:-demo}"
# The body and the guard need their outer process, which holds the lock on descriptor 9 and names the run ($2).
[[ $# -eq 0 || ( $# -eq 2 && "$MODE" =~ ^(body|guard)$ && -e "/proc/$$/fd/9" ) ]] || { echo "usage: infra/local/demo-s02.sh" >&2; exit 2; }
RUN="${2:-$$-$EPOCHREALTIME}"   # this run: the process id of the outer process, and the time
SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
PROJECT=revenueos-demo-s02
BASE=infra/local/docker-compose.yml
ART=build/demo-s02
STACK_ENV="$ART/stack.env"
SEED_ENV="$ART/seed.env"
STARTED="$ART/started"   # written by the body when it starts the stack: the run, the PostgreSQL port, the body's process id, the Temporal port
OPWIN="$ART/operator-windows.txt"
ALL_CHECKS="35 as expected, 0 different from expected"   # a check that did not run is a FAIL too

if [[ "$MODE" == demo ]]; then
  # A program started in the background by a script begins with Ctrl-C ignored, and bash cannot trap a signal that
  # was ignored when it started. Then start again, once, with the normal behaviour (SR-107).
  ignored=0
  while read -r name value; do [[ "$name" != SigIgn: ]] || ignored="$value"; done <"/proc/$$/status"
  if ((16#$ignored & 2)); then   # 2 = SIGINT; python itself ignores SIGPIPE and SIGXFSZ, so those are put back too
    exec python3 -I -c 'import os, signal, sys
for s in (signal.SIGINT, signal.SIGPIPE, signal.SIGXFSZ): signal.signal(s, signal.SIG_DFL)
os.execvp("bash", ["bash", sys.argv[1]])' "$SELF"
  fi
  # Settings from the caller's shell could name another stack, and compose prefers them to its env file.
  while IFS= read -r var; do unset "$var"; done < <(compgen -e | grep -E '^(REVENUEOS_|COMPOSE_|POSTGRES_|PG)' || true)
fi

need() { echo "demo: prerequisite missing: $*" >&2; exit 2; }
# Docker does not answer: $1 = its own error. Only the case is named and never the text: that can repeat a login from the
# caller's settings (DOCKER_HOST, a proxy) in many forms, and people paste terminal output (SR-125).
docker_unusable() {
  local what todo
  if grep -qE 'permission denied while trying to connect|connect: permission denied' <<<"$1"; then
    what="this terminal has no permission to use Docker"
    todo="open a new terminal and try again; if it still fails, run: sudo usermod -aG docker \"\$USER\"   then log out and in again"
  else
    what="docker daemon not reachable"
    todo="start Docker (Docker Desktop, or: sudo systemctl start docker), wait until it runs, then run 'make demo-s02' again"
  fi
  need "$what"$'\n'"  What to do: $todo"$'\n'"  Docker's own message is not shown here. To see it, run: docker info   (it can contain your settings: check it before you share it)"
}
compose() { docker compose -p "$PROJECT" -f "$BASE" -f infra/local/docker-compose.gate.yml --env-file "$STACK_ENV" "$@"; }
# What the project still has: containers in any state, and networks.
project_left() {
  docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" \
    && docker network ls -q --filter "label=com.docker.compose.project=$PROJECT"
}
# Remove the stack of this project. $1, $2 = its ports. By name only, so it needs neither stack.env nor the compose files.
remove_stack() {
  local left=something clean=0
  # In a session of its own: docker does not ignore a second Ctrl-C, and it would stop half-way. 3 s are enough:
  # the data is thrown away, and a PostgreSQL that is still being set up would not stop by itself.
  for _ in 1 2 3 4 5; do   # twice empty in a row: a start that was cut off may still have been creating
    setsid --wait docker compose -p "$PROJECT" down --remove-orphans --timeout 3 >>"$ART/setup.log" 2>&1 8>&- || true
    if left="$(project_left)" && [[ -z "$left" ]]; then clean=$((clean + 1)); else clean=0; fi
    ((clean < 2)) || break
  done
  ((clean == 2)) && port_free "$1" && { [[ -z "${2:-}" ]] || port_free "$2"; }
}
# Ask everything in the body's process group to stop (the API too), then after 5 s force it.
stop_body() {
  kill -TERM -- "-$1" 2>/dev/null
  for _ in $(seq 1 50); do kill -0 -- "-$1" 2>/dev/null || break; sleep 0.1; done
  kill -KILL -- "-$1" 2>/dev/null
}
# Is the stack that exists the one that a run of this copy of the repository left behind? Only if that run's note is still
# here, and every container was started from this folder with a port in the note (random ones for each run).
# A network alone does not say who made it, so it is no proof. $1, $2 = the ports in the note; $2 is empty in a note
# from before the demo had a Temporal.
stack_is_ours() {
  local id ids found
  [[ "$1" =~ ^[0-9]+$ ]] && ids="$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")" && [[ -n "$ids" ]] || return 1
  [[ -z "${2:-}" || "$2" =~ ^[0-9]+$ ]] || return 1
  for id in $ids; do
    found="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}|{{range .HostConfig.PortBindings}}{{range .}}{{.HostIp}}:{{.HostPort}}|{{end}}{{end}}' "$id")"
    [[ "$found" == "$ROOT/infra/local|127.0.0.1:$1|" || ( -n "${2:-}" && "$found" == "$ROOT/infra/local|127.0.0.1:$2|" ) ]] || return 1
  done
}
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
port_free() { python3 -I -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$1)) else 1)"; }
# The ports of the local, gate and fi stacks and of the APIs, also when those are stopped.
. infra/local/test-ports.sh
reserved=("${SHARED_STACK_PORTS[@]}" "${FI_STACK_PORTS[@]}")
if [[ -f infra/local/.env ]]; then   # the port numbers only, never a password
  while IFS='=' read -r _ port; do [[ "$port" =~ ^[0-9]+$ ]] && reserved+=("$port"); done \
    < <(grep -E '^[A-Z_]*PORT=' infra/local/.env || true)
fi
# Become one command that has only the credentials it needs: $1 = comma list of app, migration, inspector,
# relay, operator. They travel in the environment, never in an argument list.
become() {
  local creds=",$1,"; shift
  db() { printf 'postgresql://%s:%s@127.0.0.1:%s/revenueos_test' "$1" "$2" "$pg_port"; }
  export REVENUEOS_ENV=test REVENUEOS_MIGRATION_DB_ROLE=revenueos_owner
  [[ "$creds" != *,app,* ]] || export REVENUEOS_APP_DATABASE_URL="$(db revenueos_app "$app_pw")"
  [[ "$creds" != *,migration,* ]] || export REVENUEOS_MIGRATION_DATABASE_URL="$(db revenueos_owner "$owner_pw")"
  [[ "$creds" != *,relay,* ]] || export REVENUEOS_RELAY_DATABASE_URL="$(db revenueos_relay "$relay_pw")" \
    REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:$temporal_port"
  [[ "$creds" != *,inspector,* ]] || export REVENUEOS_INSPECTOR_DATABASE_URL="$(db revenueos_qa_inspector "$inspector_pw")"
  if [[ "$creds" == *,operator,* ]]; then
    export COMPOSE_PROJECT_NAME="$PROJECT" REVENUEOS_COMPOSE_FILE="$BASE" REVENUEOS_COMPOSE_ENV_FILE="$STACK_ENV" \
      REVENUEOS_DB=revenueos REVENUEOS_TEST_DB=revenueos_test REVENUEOS_OPERATOR_DB=revenueos_test \
      REVENUEOS_RELAY_PASSWORD="$relay_pw" REVENUEOS_PURGE_PASSWORD="$purge_pw" REVENUEOS_INSPECTOR_PASSWORD="$inspector_pw" \
      REVENUEOS_MONITOR_PASSWORD="$monitor_pw" REVENUEOS_AGENT_PASSWORD="$agent_pw"
  fi
  exec "$@" 4>&- 9>&-   # the lock stays with this script
}
as() { (become "$@"); }
# One line per setup step; the command's own output goes to setup.log (shown only if the step fails).
setup() {
  local label="$1"; shift
  if "$@" >>"$ART/setup.log" 2>&1; then echo "  [ok] $label"; return 0; fi
  echo "  [FAILED] $label (last lines of $ART/setup.log follow)" >&2
  tail -n 20 "$ART/setup.log" | sed -E 's#://[^/@[:space:]]+@#://(login)@#g' >&2
  exit 1
}
# An operator step (superuser over the container socket) with its SR-12 window. $1 = window label.
operator() {
  local label="$1" t0 t1 op_rc=0; shift
  t0="$(container_now)" && is_time "$t0" || no_time "$label"
  "$@" || op_rc=$?
  t1="$(container_now)" && is_time "$t1" || no_time "$label"
  echo "$label $t0 $t1" >>"$OPWIN"
  return "$op_rc"
}
is_time() { [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}\.[0-9]{3}Z$ ]]; }
# Without both times the audit could not judge the operator step, so the demo stops here (SR-107).
no_time() { echo "  [FAILED] the time of operator step $1 could not be read from the database container" >&4; exit 1; }

# ---- the outer process: wait, obey Ctrl-C, ALWAYS clean up, print the result line ---------------
finish() {
  local end_rc=$? body="${!:-}" owner="" pg_port="" temporal_port=""
  trap - EXIT
  trap '' INT TERM HUP PIPE
  set +e
  [[ -z "$body" || "$body" == "${guard:-}" ]] || stop_body "$body"
  [[ ! -f "$STARTED" ]] || read -r owner pg_port _ temporal_port <"$STARTED"
  if [[ "$owner" == "$RUN" ]]; then   # this run started the stack; never remove the stack of another run
    echo
    if remove_stack "$pg_port" "$temporal_port"; then
      rm -f "$STARTED"
      echo "Clean-up: API stopped, throwaway stack $PROJECT removed (its data was in memory only). Nothing of this demo is left running."
    else   # the note stays: with it the next start can tell that the stack is its own
      echo "Clean-up: INCOMPLETE: $PROJECT is still there; remove it with: docker compose -p $PROJECT down" >&2
      ((end_rc == 130)) || end_rc=1
    fi
    rm -f "$STACK_ENV"   # it holds the generated passwords
  fi
  if [[ -n "${guard:-}" ]]; then   # from here on there is nothing left to guard
    echo done 2>/dev/null >&8
    exec 8>&-
    wait "$guard" 2>/dev/null
  fi
  [[ "$owner" == "$RUN" ]] || ((end_rc != 2)) || exit 2   # a prerequisite is missing: need() said which
  case "$end_rc" in
    0) echo "DEMO RESULT: PASS (every check gave the expected result)"; exit 0 ;;
    130) echo "DEMO RESULT: FAIL (interrupted before the end)"; exit 1 ;;
    *) echo "DEMO RESULT: FAIL (see the lines marked FAIL or FAILED above; details in $ART/)"; exit 1 ;;
  esac
}
if [[ "$MODE" == demo ]]; then
  command -v setsid >/dev/null && command -v flock >/dev/null && command -v setpriv >/dev/null \
    || need "flock, setsid and setpriv (Ubuntu package util-linux)"
  mkdir -p "$ART"
  exec 9>"$ART/lock"
  flock -n 9 || need "another 'make demo-s02' is running"
  trap finish EXIT
  trap 'exit 130' INT TERM HUP
  exec 8> >(exec setsid bash "$SELF" guard "$RUN")   # only this process holds descriptor 8: it closes when we end
  guard=$!
  setsid setpriv --pdeathsig KILL bash "$SELF" body "$RUN" </dev/null 8>&- &
  body_rc=0
  wait "$!" || body_rc=$?   # `wait` is the one thing that a trap interrupts at once
  exit "$body_rc"
fi

# ---- the guard: cleans up in place of the outer process if that is killed the hard way (kill -9; SR-114) ----------
# Its input ends when the outer process is gone, however that happened. It holds the lock until it has finished.
if [[ "$MODE" == guard ]]; then
  trap '' INT TERM HUP PIPE
  set +e
  answer="" owner="" pg_port="" body="" temporal_port=""
  read -r answer
  [[ "$answer" != done ]] || exit 0
  sleep 1   # the kernel ends the body together with the outer process: its note below is final now
  echo "demo: the demo's main process was killed; cleaning up in its place" >&2
  [[ ! -f "$STARTED" ]] || read -r owner pg_port body temporal_port <"$STARTED"
  if [[ "$owner" == "$RUN" ]]; then
    stop_body "$body"
    if remove_stack "$pg_port" "$temporal_port"; then
      echo "Clean-up: API stopped, throwaway stack $PROJECT removed. Nothing of this demo is left running."
      rm -f "$STARTED"
    else
      echo "Clean-up: INCOMPLETE: $PROJECT is still there; run 'make demo-s02' again, or: docker compose -p $PROJECT down" >&2
    fi
    rm -f "$STACK_ENV"
  fi
  echo "DEMO RESULT: FAIL (killed before the end)"
  exit 1
fi

# ==== the body: everything from here on runs in the inner process ================================
[[ "$PPID" == "${RUN%%-*}" ]] || exit 1   # the outer process ended before this one was tied to it
exec 4>&2
rc=0

# ---- prerequisites (exit 2; nothing is started or changed before they pass) ---------------------
command -v docker >/dev/null || need "docker (Engine + Compose v2)"
docker_error="$(docker info 2>&1 >/dev/null)" || docker_unusable "$docker_error"
for f in python revenueos-migrate revenueos-seed revenueos-api revenueos-dev-token revenueos-relay; do
  [[ -x ".venv/bin/$f" ]] || need ".venv/bin/$f is missing: run 'make bootstrap'"
done
for f in tests/fixtures/create_inspector_role.sh tests/fixtures/qa_gate_env.sh infra/local/s02-operator.sh infra/local/s03-operator.sh infra/local/s04-operator.sh; do
  [[ -x "$f" ]] || need "$f missing or not executable"
done
existing="$(project_left)" || need "docker cannot list containers and networks"
if [[ -n "$existing" ]]; then
  old_port="" old_temporal_port=""
  [[ ! -f "$STARTED" ]] || read -r _ old_port _ old_temporal_port <"$STARTED"
  stack_is_ours "$old_port" "$old_temporal_port" || need "the project $PROJECT already exists, and nothing proves that this copy of the repository started it, so it is left alone. Remove it with: docker compose -p $PROJECT down   then run 'make demo-s02' again"
  echo "An earlier demo from this folder was cut off. Removing what it left: project $PROJECT, 127.0.0.1:$old_port."
  remove_stack "$old_port" "$old_temporal_port" || need "the project $PROJECT could not be removed. Remove it with: docker compose -p $PROJECT down   then run 'make demo-s02' again"
fi
pg_port="$(free_test_port "${reserved[@]}")" && temporal_port="$(free_test_port "$pg_port" "${reserved[@]}")" \
  && api_port="$(free_test_port "$pg_port" "$temporal_port" "${reserved[@]}")" \
  && [[ "$pg_port" != "$temporal_port" && "$pg_port" != "$api_port" && "$temporal_port" != "$api_port" ]] \
  || need "no three free ports on 127.0.0.1; try again"
API_URL="http://127.0.0.1:$api_port"
rm -f "${ART:?}"/*.log "${ART:?}"/*.txt "${ART:?}"/*.env "${STARTED:?}"
printf '' >"$OPWIN"   # fresh per run (SR-22: bound to this run's container)

api_pid=""
stop_api() {
  if [[ -n "$api_pid" ]] && kill -0 "$api_pid" 2>/dev/null; then
    kill -TERM "$api_pid" 2>/dev/null || true
    for _ in $(seq 1 100); do kill -0 "$api_pid" 2>/dev/null || break; sleep 0.1; done
    kill -0 "$api_pid" 2>/dev/null && kill -KILL "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  api_pid=""
}
start_api() {
  # --pdeathsig: the API ends with this script, also when the script is killed the hard way (kill -9).
  become app setpriv --pdeathsig KILL env REVENUEOS_API_HOST=127.0.0.1 REVENUEOS_API_PORT="$api_port" REVENUEOS_DB_POOL_SIZE=1 \
    .venv/bin/revenueos-api >>"$ART/api.log" 2>&1 &
  api_pid=$!
  for _ in $(seq 1 120); do
    kill -0 "$api_pid" 2>/dev/null || { echo "API exited during startup; see $ART/api.log"; return 1; }
    if python3 -I -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('$API_URL/health/ready', timeout=2).status == 200 else 1)" 2>/dev/null; then
      return 0
    fi
    sleep 0.5
  done
  echo "API not ready at $API_URL/health/ready after 60 s; see $ART/api.log"
  return 1
}

# ---- the demo steps -----------------------------------------------------------------------------
steps() {
  as inspector,relay,app tests/fixtures/qa_gate_env.sh --seed-env "$SEED_ENV" --api-url "$API_URL" \
    --api-log "$ART/api.log" --api-pid "$api_pid" --no-seed-cmd -- .venv/bin/python -I - "$ART" <<'PY'
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text

from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.held_events import held_events

ART = Path(sys.argv[1])
URL = os.environ["REVENUEOS_API_URL"]
TOKENS = {"A": os.environ["REVENUEOS_TOKEN_TENANT_A"], "B": os.environ["REVENUEOS_TOKEN_TENANT_B"]}
UNKNOWN = str(uuid.uuid4())  # a goal id that does not exist
passed = failed = 0
sent: list[tuple[str, str]] = []  # every command: what it was, and the request id the API gave it


class Fatal(Exception):
    """The demo cannot go on. The message is safe to print."""


# ---- report
def step(number: int, title: str) -> None:
    print(f"\nStep {number}  {title}")


def check(label: str, did: str, expected: str | list[str], actual: str | list[str], note: str = "") -> None:
    global passed, failed
    ok = expected == actual
    passed, failed = passed + ok, failed + (not ok)

    def show(name: str, value: str | list[str]) -> None:
        first, *rest = [value] if isinstance(value, str) else value or ["(nothing)"]
        print(f"       {name:<9} {first}")
        for line in rest:
            print(f"                 {line}")

    print(f"  {label}  did:      {did}")
    show("expected:", expected)
    show("actual:", actual)
    if note:
        show("note:", note)
    print(f"       result:   {'PASS' if ok else 'FAIL (actual differs from expected)'}", flush=True)


# ---- the API
def call(tenant: str, method: str, path: str, body: dict | None = None, key: str = "") -> tuple[int, dict, str]:
    """-> (HTTP status, JSON answer, request id). Status 0 means no answer at all."""
    headers = {"Authorization": f"Bearer {TOKENS[tenant]}"}
    if body is not None:
        headers |= {"Content-Type": "application/json", "Idempotency-Key": key}
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(URL + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=15) as r:
            status, raw, rid = int(r.status), r.read(), r.headers.get("x-request-id", "")
    except urllib.error.HTTPError as exc:
        status, raw, rid = int(exc.code), exc.read(), exc.headers.get("x-request-id", "")
    except OSError:
        return 0, {}, ""
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}, rid


def said(status: int, answer: dict) -> str:
    """The answer in words. Used for actual values only."""
    if status in (200, 202):
        return f'yes (HTTP {status}), the goal is now "{answer.get("status")}"'
    return f"refused (HTTP {status}), reason {answer.get('code')}"


def create(number: int) -> tuple[str, str]:
    deadline = (dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).replace(microsecond=0).isoformat()
    goal = json.loads(Path("docs/contracts/examples/goal_create.valid.json").read_text(encoding="utf-8"))
    goal["intent"] = f"S02 demo goal {number} (synthetic)"
    goal["execution"]["deadline"] = deadline
    status, answer, _ = call("A", "POST", "/v1/goals", goal, f"demo-s02-create-{number}")
    if status != 202 or not answer.get("goal_id"):
        raise Fatal(f"goal {number} was not accepted (HTTP {status})")
    return str(answer["goal_id"]), said(status, answer)


def command(label: str, tenant: str, goal: str, name: str, version: int, key: str) -> tuple[int, dict]:
    body = {"command": name, "expected_row_version": version, "reason_code": "operator_request"}
    status, answer, request_id = call(tenant, "POST", f"/v1/goals/{goal}/commands", body, key)
    sent.append((label, request_id))
    return status, answer


def events(goal: str) -> str:
    status, page, _ = call("A", "GET", f"/v1/goals/{goal}/events")
    if status != 200:
        return f"no event list (HTTP {status})"
    return ", ".join(e["event_type"] for e in page["events"]) or "(empty)"


def state(goal: str) -> str:
    status, answer, _ = call("A", "GET", f"/v1/goals/{goal}")
    if status != 200:
        return f"no goal (HTTP {status})"
    return f'"{answer.get("status")}", version {answer.get("row_version")}, events: {events(goal)}'


# ---- the database (read-only inspector) and the relay
ENGINE = create_engine(to_sqlalchemy_url(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]),
                       isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 10})


def rows(sql: str, **params: object) -> list[tuple]:
    with ENGINE.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql), params)]


def queue() -> str:
    waiting, delivered = rows("SELECT count(*) FILTER (WHERE published_at IS NULL), count(published_at) FROM outbox_events")[0]
    return f"{waiting} waiting, {delivered} delivered, {rows('SELECT count(*) FROM consumer_inbox')[0][0]} inbox rows"


def inbox_per_event() -> str:
    one, none, more = rows("""
        SELECT count(*) FILTER (WHERE n = 1), count(*) FILTER (WHERE n = 0), count(*) FILTER (WHERE n > 1)
          FROM (SELECT count(i.event_id) AS n FROM domain_events e
                  LEFT JOIN consumer_inbox i ON i.tenant_id = e.tenant_id AND i.event_id = e.id GROUP BY e.id) x""")[0]
    return f"events with exactly 1 inbox row: {one}, with none: {none}, with more than 1: {more}"


def one_event(goal: str) -> str:
    found = rows("""SELECT o.published_at IS NOT NULL,
                           (SELECT count(*) FROM consumer_inbox i WHERE i.tenant_id = o.tenant_id AND i.event_id = o.id)
                      FROM outbox_events o WHERE o.aggregate_id = CAST(:goal AS uuid)""", goal=goal)
    return "; ".join(f"{'marked' if done else 'not marked'} as delivered, inbox rows: {n}" for done, n in found) or "no event"


def relay(**extra: str) -> str:
    """One real run. It gets the relay and app URLs and the address of Temporal only, never the tokens or the inspector URL of this process."""
    keep = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "REVENUEOS_ENV", "REVENUEOS_MIGRATION_DB_ROLE",
                                       "REVENUEOS_RELAY_DATABASE_URL", "REVENUEOS_APP_DATABASE_URL",
                                       "REVENUEOS_TEMPORAL_ADDRESS") if k in os.environ}
    done = subprocess.run([".venv/bin/revenueos-relay", "--once"], env=keep | extra, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120, check=False)
    output = done.stdout + done.stderr
    with (ART / "relay.log").open("a", encoding="utf-8") as log:
        log.write(output + f"== exit {done.returncode}\n")
    delivered = sum(json.loads(line).get("outcome") == "acknowledged" for line in output.splitlines() if line.startswith("{"))
    end = {0: "finished normally", -9: "was killed"}.get(done.returncode, f"ended with exit code {done.returncode}")
    return f"the relay {end}, events delivered: {delivered}"


# ---- the nine steps
def main() -> None:
    step(1, "Create a goal, pause it, cancel it (goal 1)")
    goal1, answer1 = create(1)
    check("1.1", "tenant A creates a goal", 'yes (HTTP 202), the goal is now "accepted"', answer1)
    check("1.2", "read the event list", "goal.created", events(goal1))
    got = command("pause goal 1", "A", goal1, "pause", 1, "demo-s02-g1-pause")
    check("1.3", "tenant A pauses the goal", 'yes (HTTP 200), the goal is now "paused"', said(*got))
    check("1.4", "read the event list", "goal.created, goal.paused", events(goal1))
    got = command("cancel goal 1", "A", goal1, "cancel", 2, "demo-s02-g1-cancel")
    check("1.5", "tenant A cancels the goal", 'yes (HTTP 200), the goal is now "cancelled"', said(*got))
    check("1.6", "read the event list", "goal.created, goal.paused, goal.cancelled", events(goal1))

    step(2, "Resume: it works on a paused goal; where it is not allowed, it is refused and changes nothing")
    got = command("resume goal 1 (cancelled)", "A", goal1, "resume", 3, "demo-s02-g1-resume")
    check("2.1", "tenant A tries to resume the cancelled goal 1", "refused (HTTP 409), reason invalid_transition", said(*got))
    check("2.2", "read goal 1 again: nothing changed",
          '"cancelled", version 3, events: goal.created, goal.paused, goal.cancelled', state(goal1))
    goal2, _ = create(2)
    got = command("pause goal 2", "A", goal2, "pause", 1, "demo-s02-g2-pause")
    check("2.3", "tenant A creates goal 2 and pauses it", 'yes (HTTP 200), the goal is now "paused"', said(*got))
    got = command("resume goal 2 (paused)", "A", goal2, "resume", 2, "demo-s02-g2-resume")
    check("2.4", "tenant A resumes the paused goal 2", 'yes (HTTP 200), the goal is now "accepted"', said(*got),
          "it goes back to the status it had when it was paused (D-55); in S02 this was refused (D-45)")
    check("2.5", "read goal 2 again: one step further", '"accepted", version 3, events: goal.created, goal.paused, goal.resumed',
          state(goal2))
    got = command("resume goal 2 again (not paused)", "A", goal2, "resume", 3, "demo-s02-g2-resume-again")
    check("2.6", "tenant A tries to resume goal 2 again, which is not paused any more",
          "refused (HTTP 409), reason invalid_transition", said(*got))
    check("2.7", "read goal 2 again: nothing changed", '"accepted", version 3, events: goal.created, goal.paused, goal.resumed',
          state(goal2))

    step(3, "The same command sent twice has one effect (goal 3)")
    goal3, _ = create(3)
    first = command("pause goal 3", "A", goal3, "pause", 1, "demo-s02-g3-pause")
    check("3.1", "tenant A creates goal 3 and pauses it", 'yes (HTTP 200), the goal is now "paused"', said(*first))
    second = command("the same pause of goal 3, sent again", "A", goal3, "pause", 1, "demo-s02-g3-pause")
    check("3.2", "send exactly the same pause again (same key)", "the same answer as the first time",
          "the same answer as the first time" if second == first else f"a different answer: {said(*second)}")
    check("3.3", "read goal 3: paused once, not twice", '"paused", version 2, events: goal.created, goal.paused', state(goal3))

    step(4, "A command based on an outdated version is refused")
    got = command("cancel goal 3 with old version 1", "A", goal3, "cancel", 1, "demo-s02-g3-old")
    check("4.1", "tenant A cancels goal 3, but names version 1 (it is at version 2)",
          "refused (HTTP 409), reason version_conflict", said(*got))
    check("4.2", "read goal 3 again: nothing changed", '"paused", version 2, events: goal.created, goal.paused', state(goal3))

    step(5, "Another tenant cannot see or change the goal")

    def as_b(number: int, did: str, theirs: tuple, unknown: tuple) -> None:
        plain = [(s, {k: v for k, v in a.items() if k != "request_id"}) for s, a, *_ in (theirs, unknown)]
        check(f"5.{number}", f"tenant B {did} goal 3 of tenant A, then a goal that does not exist",
              ["refused (HTTP 404), reason not_found", "both answers are the same"],
              [said(*theirs[:2]), "both answers are the same" if plain[0] == plain[1] else f"unknown goal: {said(*unknown[:2])}"])

    as_b(1, "reads", call("B", "GET", f"/v1/goals/{goal3}"), call("B", "GET", f"/v1/goals/{UNKNOWN}"))
    as_b(2, "reads the events of", call("B", "GET", f"/v1/goals/{goal3}/events"), call("B", "GET", f"/v1/goals/{UNKNOWN}/events"))
    as_b(3, "cancels", command("tenant B cancels goal 3", "B", goal3, "cancel", 2, "demo-s02-b-1"),
         command("tenant B cancels an unknown goal", "B", UNKNOWN, "cancel", 2, "demo-s02-b-2"))
    check("5.4", "tenant A reads goal 3: nothing changed", '"paused", version 2, events: goal.created, goal.paused', state(goal3))

    step(6, "Each command leaves one audit record, also a refused one")
    records = rows("SELECT request_id, outcome FROM audit_log")
    found = []
    for label, request_id in sent:
        outcomes = [o for r, o in records if r == request_id]
        found.append(f"{label}: {len(outcomes)} record" + ("" if len(outcomes) == 1 else "s") + "".join(f", {o}" for o in outcomes))
    check("6.1", "look up the audit record of every command sent above", [
        "pause goal 1: 1 record, applied",
        "cancel goal 1: 1 record, applied",
        "resume goal 1 (cancelled): 1 record, refused",
        "pause goal 2: 1 record, applied",
        "resume goal 2 (paused): 1 record, applied",
        "resume goal 2 again (not paused): 1 record, refused",
        "pause goal 3: 1 record, applied",
        "the same pause of goal 3, sent again: 0 records",
        "cancel goal 3 with old version 1: 1 record, refused",
        "tenant B cancels goal 3: 1 record, refused",
        "tenant B cancels an unknown goal: 1 record, refused",
    ], found, "the repeated pause is the same command, so it keeps the one record of the first time")
    check("6.2", "count all audit records", "10 audit records", f"{len(records)} audit records")

    step(7, "The relay delivers each waiting event once")
    print("  The relay is the program that passes events on. Since S03 it tells the workflow service, Temporal, that a goal")
    print("  has changed, and writes one inbox row for each event it delivered. No worker runs in this demo, so nothing")
    print("  works on the goals.")
    check("7.1", "count before the relay runs", "8 waiting, 0 delivered, 0 inbox rows", queue())
    check("7.2", "run the relay", "the relay finished normally, events delivered: 8", relay())
    check("7.3", "count again", "0 waiting, 8 delivered, 8 inbox rows", queue())
    check("7.4", "run the relay a second time", "the relay finished normally, events delivered: 0", relay())
    check("7.5", "count the inbox rows of each event",
          "events with exactly 1 inbox row: 8, with none: 0, with more than 1: 0", inbox_per_event())

    step(8, "The relay is killed in the middle of a delivery")
    goal4, _ = create(4)
    killed = relay(REVENUEOS_FAULT_INJECT="relay_kill_after_deliver", REVENUEOS_RELAY_TEST_LEASE_MS="2000")
    check("8.1", "create goal 4 (one new event); kill the relay after it delivered the event, before it noted that",
          "the relay was killed, events delivered: 0", killed)
    check("8.2", "look at that event", "not marked as delivered, inbox rows: 1", one_event(goal4))
    time.sleep(3)  # the killed relay had reserved the event for 2 seconds
    check("8.3", "run the relay again, normally: it takes the same event once more",
          "the relay finished normally, events delivered: 1", relay())
    check("8.4", "look at that event: still recorded exactly once", "marked as delivered, inbox rows: 1", one_event(goal4))
    check("8.5", "count the inbox rows of each event, all goals",
          "events with exactly 1 inbox row: 9, with none: 0, with more than 1: 0", inbox_per_event())

    step(9, "No event is stuck")
    with ENGINE.connect() as conn:
        stuck = held_events(conn)
    check("9.1", "ask the operator check's question, read-only: which events are stopped, late or without inbox row?",
          "stuck events: 0", f"stuck events: {len(stuck)}", "the operator's own command runs below, after the demo steps")


try:
    main()
except Fatal as exc:
    sys.exit(f"demo: CANNOT CONTINUE: {exc}")
except KeyboardInterrupt:
    sys.exit(130)
except Exception as exc:  # the type only: a message could quote a connection string
    sys.exit(f"demo: CANNOT CONTINUE: {type(exc).__name__}")
total = f"{passed} as expected, {failed} different from expected"
print(f"\nChecks: {total}.")
(ART / "checks.txt").write_text(total + "\n", encoding="utf-8")
sys.exit(1 if failed else 0)
PY
}

echo "Revenue OS - S02 demo: pause, resume and cancel a goal; events; audit records; the relay"
echo "Synthetic tenants only, on a throwaway stack of its own ($PROJECT, 127.0.0.1, data in memory):"
echo "PostgreSQL on port $pg_port and the workflow service Temporal on port $temporal_port."
echo "Your local database is not touched. Nothing is sent to anyone."

# ---- setup --------------------------------------------------------------------------------------
echo
echo "Setup (details in $ART/setup.log)"
echo "$RUN $pg_port $$ $temporal_port" >"$STARTED"
new_password() { python3 -I -c 'import secrets; print("demo-" + secrets.token_hex(20))'; }
superuser_pw="$(new_password)" owner_pw="$(new_password)" app_pw="$(new_password)"
relay_pw="$(new_password)" purge_pw="$(new_password)" inspector_pw="$(new_password)" monitor_pw="$(new_password)" agent_pw="$(new_password)"
for value in "$superuser_pw" "$owner_pw" "$app_pw" "$relay_pw" "$purge_pw" "$inspector_pw" "$monitor_pw" "$agent_pw"; do
  [[ "$value" =~ ^demo-[0-9a-f]{40}$ ]] || { echo "  [FAILED] python3 could not generate the passwords" >&2; exit 1; }
done
( umask 077; cat >"$STACK_ENV" <<ENV
REVENUEOS_GATE_PG_PORT=$pg_port
REVENUEOS_GATE_TEMPORAL_PORT=$temporal_port
POSTGRES_SUPERUSER=revenueos_local_superuser
POSTGRES_SUPERUSER_PASSWORD=$superuser_pw
REVENUEOS_OWNER_USER=revenueos_owner
REVENUEOS_OWNER_PASSWORD=$owner_pw
REVENUEOS_APP_USER=revenueos_app
REVENUEOS_APP_PASSWORD=$app_pw
REVENUEOS_DB=revenueos
REVENUEOS_TEST_DB=revenueos_test
ENV
)
setup "blank PostgreSQL started (first run downloads the image)" compose up -d --wait --wait-timeout 180 postgres
setup "blank Temporal started (first run downloads the image)" compose up -d --wait --wait-timeout 180 temporal
setup "relay and purge roles created (operator step, before the migration)" \
  operator s02-step-a as operator infra/local/s02-operator.sh before-migration
setup "monitor role created (operator step, before the migration)" \
  operator s03-before as operator infra/local/s03-operator.sh before-migration
setup "agent role created (operator step, before the migration)" \
  operator s04-before as operator infra/local/s04-operator.sh before-migration
setup "schema migrated from blank (owner role)" as migration .venv/bin/revenueos-migrate upgrade head
setup "purge role may delete expired keys (operator step, after the migration)" \
  operator s02-step-b as operator infra/local/s02-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S03 operator step, after the migration)" \
  operator s03-after as operator infra/local/s03-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S04 operator step, after the migration)" \
  operator s04-after as operator infra/local/s04-operator.sh after-migration
setup "synthetic tenants seeded" as migration .venv/bin/revenueos-seed --env-file "$SEED_ENV"
setup "read-only inspector role provisioned (used to count the rows)" \
  operator inspector as operator tests/fixtures/create_inspector_role.sh
setup "API started on $API_URL (app role only)" start_api

# ---- steps 1-9 ----------------------------------------------------------------------------------
steps_rc=0
steps || steps_rc=$?
((steps_rc == 0)) || rc=1
if [[ "$(cat "$ART/checks.txt" 2>/dev/null)" != "$ALL_CHECKS" ]]; then
  echo "Not every check ran and passed (needed: $ALL_CHECKS)."
  rc=1
fi
stop_api

# ---- the operator check and the S01-SEC-19 superuser-use audit of this run's connection log -----
echo
echo "Safety checks after the demo steps"
echo "  did:      run the operator check for stuck events (s02-operator.sh check-events, all tenants)"
echo "  expected: 0 finding(s), exit code 0"
op_rc=0
operator s02-check-events as operator infra/local/s02-operator.sh check-events >"$ART/check-events.log" 2>&1 || op_rc=$?
op_actual="$(grep -oE '[0-9]+ finding\(s\)' "$ART/check-events.log" || echo "no result"), exit code $op_rc"
echo "  actual:   $op_actual"
if [[ "$op_actual" == "0 finding(s), exit code 0" ]]; then echo "  result:   PASS"; else echo "  result:   FAIL (see $ART/check-events.log)"; rc=1; fi
echo
compose logs --no-color --no-log-prefix postgres >"$ART/postgres.log" 2>&1
if .venv/bin/python -I infra/local/audit_pg_connections.py "$ART/postgres.log" --app-user revenueos_app --forbidden-users revenueos_local_superuser,postgres \
     --operator-windows "$OPWIN" --operator-app-names psql >"$ART/audit.log" 2>&1; then
  echo "  [ok] superuser audit: no superuser session over the network, and none in the container outside the operator steps"
else
  echo "  [FAILED] superuser-use audit (last lines of $ART/audit.log follow)" >&2
  tail -n 20 "$ART/audit.log" >&2
  rc=1
fi
exit "$rc"
