#!/usr/bin/env bash
# Revenue OS — S01 one-command demo (ROS-009; blueprint §19, kickoff §4 "EXIT S01") on the DEDICATED,
# EPHEMERAL gate database. Synthetic tenants only; the developer stack (revenueos-local, 55432) and its
# volume are never touched.
#
#   make demo                         # == infra/local/demo-s01.sh
#   KEEP=1 make demo                  # leave the gate PostgreSQL running afterwards for a manual look
#
# Setup (same building blocks and order as gate-s01.sh steps 1-5; details -> build/demo-s01/setup.log)
#   fresh gate PostgreSQL (compose project `revenueos-gate`, tmpfs data, port REVENUEOS_GATE_PG_PORT
#   25433) -> migrate from blank as the owner -> seed the synthetic tenants -> inspector (Q-61 (ADR-Q2)
#   operator step over the container socket; SR-12 window recorded) -> API (`revenueos-api`, test
#   profile, app URL only, pool size 1, 127.0.0.1).
# Demo steps (infra/local/demo_s01.py, through the real API over HTTP; each prints did/expected/actual)
#   1  POST /v1/goals (tenant A) -> 202; rows 0/0/0 before, 1/1/1 after
#   2  same request, same Idempotency-Key -> 202, same goal_id and event_id; rows still 1/1/1
#   3  same key, changed body -> 409 idempotency_key_conflict; rows still 1/1/1
#   4  tenant B reads tenant A's goal -> 404 not_found, same answer as for an id that does not exist
#   5  forced error / no half-commit: NOT SHOWN here (needs a second, fault-configured API process;
#      failure injection runs on the throwaway stack only). Shown by `make gate-fi`.
#   6  this script stops the API process and starts a new one; GET and the replay still return the goal
#   7  the goals / goal_requests / outbox_events counts and rows, read with the read-only inspector
# Afterwards: stop the API, S01-SEC-19 audit of the connection log (no superuser session over TCP), and
# ALWAYS (also after a failure or Ctrl-C) remove the gate stack again, unless KEEP=1. `compose down` only:
# the data is on tmpfs, no volume exists and none is ever removed.
#
# The demo refuses to start (exit 2) when the gate stack already exists, so it never discards the
# database of another run: stop that one first with `make gate-down`.
#
# Exit codes: 0 PASS (every check as expected); 1 FAIL (a setup step, a check, the audit or the
#             teardown); 2 prerequisite missing.
# Outputs (git-ignored): build/demo-s01/* (setup.log, api.log, state.json, postgres.log, audit.log),
# infra/local/.state/demo-s01-seed.env (tenant ids only). No secret is printed or written: tokens are
# minted into the helper's process environment only (tests/fixtures/qa_gate_env.sh).
# REVENUEOS_DEMO_SELFTEST_FAIL=1: self-test of the demo; check 4.2 expects a wrong status on purpose,
# so the run must end with `DEMO RESULT: FAIL` and exit 1.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

RUN="infra/local/run-with-env.sh --stack gate --db test --profile test"
ART=build/demo-s01
STATE=infra/local/.state
SEED_ENV="$STATE/demo-s01-seed.env"
. infra/local/test-ports.sh
API_PORT="${REVENUEOS_GATE_API_PORT:-$GATE_API_PORT}"
API_URL="http://127.0.0.1:${API_PORT}"
OPWIN="$ART/operator-windows.txt"
KEEP="${KEEP:-0}"

need() { echo "demo: prerequisite missing: $*" >&2; exit 2; }
compose() { $RUN compose "$@"; }
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
port_free() { python3 -I -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$1)) else 1)"; }
# One line per setup step; the command's own output goes to setup.log (shown only if the step fails).
setup() {
  local label="$1"; shift
  if "$@" >>"$ART/setup.log" 2>&1; then echo "  [ok] $label"; return 0; fi
  echo "  [FAILED] $label (last lines of $ART/setup.log follow)" >&2
  tail -n 20 "$ART/setup.log" | sed -E 's#://[^/@[:space:]]+@#://(login)@#g' >&2
  exit 1
}

# ---- prerequisites (fail loudly, exit 2; nothing is started or changed before they pass) --------
[[ "$KEEP" == 0 || "$KEEP" == 1 ]] || need "KEEP must be 0 or 1"
[[ "$API_PORT" =~ ^[0-9]{4,5}$ ]] || need "REVENUEOS_GATE_API_PORT must be numeric"
[[ -f "${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}" ]] || need "infra/local/.env; run: cp infra/local/.env.example infra/local/.env"
command -v docker >/dev/null || need "docker (Engine + Compose v2)"
docker info >/dev/null 2>&1 || need "docker daemon not reachable"
[[ -x .venv/bin/python && -x .venv/bin/revenueos-migrate && -x .venv/bin/revenueos-seed && -x .venv/bin/revenueos-api \
   && -x .venv/bin/revenueos-dev-token ]] || need "root .venv incomplete: run 'make bootstrap'"
for f in tests/fixtures/create_inspector_role.sh tests/fixtures/qa_gate_env.sh; do
  [[ -x "$f" ]] || need "$f missing or not executable"
done
pg_port="$($RUN printenv REVENUEOS_PG_HOST_PORT)"   # run-with-env.sh validates infra/local/.env (exit 2)
existing="$(compose ps -aq)"
[[ -z "$existing" ]] || need "the gate stack (project revenueos-gate) already exists: another run is using it, or an earlier one left it up. Stop it with 'make gate-down', then run 'make demo' again"
port_free "$pg_port" || need "port $pg_port (gate PostgreSQL) is already in use"
port_free "$API_PORT" || need "port $API_PORT is already in use (set REVENUEOS_GATE_API_PORT)"
mkdir -p "$ART" "$STATE"
chmod 700 "$STATE"
rm -f "$ART"/*.log "$ART"/*.txt "$ART"/*.json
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
  $RUN --dsns app env REVENUEOS_API_HOST=127.0.0.1 REVENUEOS_API_PORT="$API_PORT" REVENUEOS_DB_POOL_SIZE=1 \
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
# The demo steps: inspector URL only (read-only), tenant ids + synthetic tokens from qa_gate_env.sh.
helper() {
  $RUN --dsns inspector -- tests/fixtures/qa_gate_env.sh --seed-env "$SEED_ENV" --api-url "$API_URL" \
    --api-log "$ART/api.log" --api-pid "$api_pid" --no-seed-cmd -- \
    .venv/bin/python -I infra/local/demo_s01.py "$1" --state "$ART/state.json"
}

# ---- always: stop the API, remove the gate stack (unless KEEP=1), print the result line ---------
rc=0 started=0 completed=0
finish() {
  local trc=$?
  trap - EXIT INT TERM
  set +e
  stop_api
  if ((started)); then
    echo
    if [[ "$KEEP" == 1 ]]; then
      echo "KEEP=1: the gate PostgreSQL is left running (127.0.0.1:$pg_port, database revenueos_test, data in memory)."
      echo "  look at the rows again:  $RUN --dsns inspector .venv/bin/python -I infra/local/demo_s01.py rows"
      echo "  stop it when done:       make gate-down"
    else
      compose down --remove-orphans >>"$ART/setup.log" 2>&1
      if [[ -z "$(compose ps -aq 2>/dev/null)" ]] && port_free "$pg_port"; then
        echo "Cleanup: API stopped, gate stack removed (its data was in memory only). Nothing is left running."
      else
        echo "Cleanup: INCOMPLETE: the gate stack is still there; stop it with 'make gate-down'." >&2
        rc=1
      fi
    fi
  fi
  if ((trc == 0 && rc == 0 && completed)); then
    echo "DEMO RESULT: PASS (every check gave the expected result; step 5 is shown by 'make gate-fi', not by this demo)"
    exit 0
  fi
  if ((trc == 130)); then echo "DEMO RESULT: FAIL (interrupted before the end)"; exit 1; fi
  echo "DEMO RESULT: FAIL (see the lines marked FAIL or FAILED above; details in $ART/)"
  exit 1
}
trap finish EXIT
trap 'exit 130' INT TERM

echo "Revenue OS - S01 demo (ROS-009): goal intake through the real API, on a blank database"
echo "Synthetic tenants only. Dedicated gate stack (project revenueos-gate, 127.0.0.1:$pg_port, data in memory);"
echo "your local database is not touched."
if [[ "${REVENUEOS_DEMO_SELFTEST_FAIL:-}" == 1 ]]; then
  echo "SELF-TEST MODE (REVENUEOS_DEMO_SELFTEST_FAIL=1): check 4.2 expects a wrong result on purpose; this run must end FAIL."
fi

# ---- setup (gate-s01.sh steps 1-5) --------------------------------------------------------------
echo
echo "Setup (details in $ART/setup.log)"
started=1
setup "blank PostgreSQL started (first run downloads the image)" compose up -d --wait --wait-timeout 180 postgres
op_start="$(container_now)"
setup "relay and purge roles created (operator step, before the migration)" $RUN --dsns s02-operator infra/local/s02-operator.sh before-migration
setup "monitor role created (operator step, before the migration)" $RUN --dsns s03-operator infra/local/s03-operator.sh before-migration
setup "agent role created (operator step, before the migration)" $RUN --dsns s04-operator infra/local/s04-operator.sh before-migration
setup "schema migrated from blank (owner role)" $RUN --dsns migration .venv/bin/revenueos-migrate upgrade head
setup "purge role may delete expired keys (operator step, after the migration)" $RUN --dsns s02-operator infra/local/s02-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S03 operator step, after the migration)" $RUN --dsns s03-operator infra/local/s03-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S04 operator step, after the migration)" $RUN --dsns s04-operator infra/local/s04-operator.sh after-migration
echo "operator-steps $op_start $(container_now)" >>"$OPWIN"
setup "synthetic tenants seeded (tenant ids -> $SEED_ENV)" $RUN --dsns migration .venv/bin/revenueos-seed --env-file "$SEED_ENV"
chmod 600 "$SEED_ENV"
op_start="$(container_now)"
setup "read-only inspector role provisioned (used to show the rows)" $RUN --dsns inspector tests/fixtures/create_inspector_role.sh
echo "inspector $op_start $(container_now)" >>"$OPWIN"
setup "API started on $API_URL (app role only)" start_api

# ---- steps 1-5, restart, steps 6-7 --------------------------------------------------------------
helper before-restart || { echo "demo: steps 1-5 could not be completed" >&2; exit 1; }

echo
echo "Restarting the API (the database keeps running) ..."
old_pid="$api_pid"
stop_api
if kill -0 "$old_pid" 2>/dev/null || ! port_free "$API_PORT"; then echo "  [FAILED] the old API process is still running" >&2; exit 1; fi
echo "  [ok] old API process stopped; nothing is listening on $API_URL"
setup "new API process started on $API_URL" start_api

helper after-restart || rc=1

# ---- stop the API, then the S01-SEC-19 superuser-use audit of this run's connection log ---------
stop_api
echo
echo "Safety check (S01-SEC-19 audit of the PostgreSQL connection log; details in $ART/audit.log)"
compose logs --no-color --no-log-prefix postgres >"$ART/postgres.log" 2>&1
if .venv/bin/python -I infra/local/audit_pg_connections.py "$ART/postgres.log" --app-user revenueos_app \
     --operator-windows "$OPWIN" --operator-app-names psql >"$ART/audit.log" 2>&1; then
  echo "  [ok] no superuser database session over the network during the demo"
else
  echo "  [FAILED] superuser-use audit (last lines of $ART/audit.log follow)" >&2
  tail -n 20 "$ART/audit.log" >&2
  rc=1
fi
completed=1
