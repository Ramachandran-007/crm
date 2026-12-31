#!/usr/bin/env bash
# Revenue OS: DISPOSABLE failure-injection stack (QA-owned test fixture).
#
# S01-ratified §8.5 "S01 gate conditions": failure injection must be 5/5, with the restart tests run on a
# THROWAWAY PostgreSQL with persistent storage, never the shared local or gate stacks. Q-100 (SRQ-3): the indirect
# superuser-membership boot case runs here too, never on the shared stacks.
#
#   tests/fixtures/fi_stack.sh [--project P] [--pg-port N] [--api-port N] [--faulty-port N] COMMAND
#
# COMMAND
#   up         create the stack: own compose project P (default revenueos-fi) from the UNCHANGED platform base
#              file + tests/fixtures/fi/docker-compose.fi.yml, own host port, own NAMED volume P_pgdata;
#              freshly generated throwaway credentials (build/fi/P/compose.env, mode 600, never committed);
#              S02 operator step A (relay and purge roles) -> S03 and S04 step (monitor, agent role) -> migrate (owner) ->
#              S02 operator step B -> comparison with the reviewed role catalog (S03 and S04 operator) -> seed ->
#              inspector (Q-61 (ADR-Q2) operator step) -> Q-100 probe chain (operator step, Q-84 (PROBE-01)) ->
#              start the API (test profile, pool 1) and a faulty API (after_goal_insert).
#   run -- CMD exec CMD with the QA gate environment for this stack (DSNs app + inspector + relay + purge,
#              tenant ids, fresh tokens via qa_gate_env.sh, and the destructive hooks below pointing at THIS
#              project only).
#   pg-stop    REVENUEOS_PG_STOP_CMD:  stop this project's PostgreSQL container (data kept in the volume).
#   pg-start   REVENUEOS_PG_START_CMD: start it again and wait until healthy.
#   restart    REVENUEOS_RESTART_CMD:  stop both APIs, stop + start PostgreSQL, start both APIs, wait ready.
#   status     print project, ports, container state, volume and API pids (no secrets).
#   down       stop both APIs, drop + verify the probe roles, `compose down` (never -v), then remove ONLY the
#              volume P_pgdata by exact name, and delete build/fi/P. Verifies nothing of P is left.
#
# Refusals (exit 2, before Docker is called): a project other than ^revenueos-fi(-[a-z0-9]+)*$ (so never
# revenueos-local or revenueos-gate); the dev (55432) or gate (25433) PostgreSQL ports, or the ports set
# in infra/local/.env (only the two port keys are read); the dev/gate API ports 8000, 8001, 28100; equal
# ports; REVENUEOS_ENV other than local/test; and any CI run outside the one narrow CI allowance below.
#
# CI ALLOWANCE (owner ruling S01-ratified §8.6: a hosted CI run is required for S01; SECURITY REVIEW: this
# is a relaxation of the earlier "CI=true needs REVENUEOS_FI_ALLOW_CI=1" rule, narrowed). A run counts as
# CI when CI or GITHUB_ACTIONS is set to any non-empty value. In CI the script proceeds ONLY when ALL hold:
#   * GITHUB_ACTIONS=true and RUNNER_ENVIRONMENT=github-hosted   (an ephemeral GitHub-hosted VM; a
#     self-hosted runner, an unset RUNNER_ENVIRONMENT or any other CI system is refused);
#   * REVENUEOS_FI_ALLOW_CI=1                                      (explicit opt-in, set by the workflow job);
#   * the project is exactly revenueos-fi                         (the default; no revenueos-fi-* variants).
# Every other refusal above applies unchanged in CI (shared project names and ports, profile local/test),
# and `down` still never runs `compose down -v`. infra/local/rotate_local_passwords.py keeps its own CI
# refusal (SR-22: rotation stays local-only); nothing here touches it.
#
# The superuser is used only by the container's own init and by the operator steps here, over the
# container's Unix socket (`compose exec ... psql`, host [local]); never by the API or the tests.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
die() { echo "fi_stack: $*" >&2; exit 2; }
log() { printf '== fi_stack [%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }

. infra/local/test-ports.sh
PROJECT="${REVENUEOS_FI_PROJECT:-revenueos-fi}"
PG_PORT="${REVENUEOS_FI_PG_PORT:-$FI_PG_PORT}"
API_PORT="${REVENUEOS_FI_API_PORT:-$FI_API_PORT}"
FAULTY_PORT="${REVENUEOS_FI_FAULTY_PORT:-$FI_FAULTY_PORT}"
while (($#)); do
  case "$1" in
    --project) PROJECT="${2:?}"; shift 2 ;;
    --pg-port) PG_PORT="${2:?}"; shift 2 ;;
    --api-port) API_PORT="${2:?}"; shift 2 ;;
    --faulty-port) FAULTY_PORT="${2:?}"; shift 2 ;;
    -*) die "unknown option $1" ;;
    *) break ;;
  esac
done
CMD="${1:-}"; [[ -n "$CMD" ]] && shift
case "$CMD" in up|down|run|pg-stop|pg-start|restart|status) ;; *) die "usage: $0 [opts] up|run -- CMD|pg-stop|pg-start|restart|status|down" ;; esac

# ---- refusals (no Docker call before these) ---------------------------------------------------------
case "$PROJECT" in revenueos-local|revenueos-gate) die "refusing project '$PROJECT' (shared stack)" ;; esac
[[ "$PROJECT" =~ ^revenueos-fi(-[a-z0-9]+)*$ ]] || die "project must match ^revenueos-fi(-[a-z0-9]+)*\$ (got '$PROJECT')"
[[ ! "$PROJECT" =~ -s02(-|$) ]] || die "refusing project '$PROJECT': names with -s02 belong to s02_scratch.sh (SR-104)"
for p in "$PG_PORT" "$API_PORT" "$FAULTY_PORT"; do
  [[ "$p" =~ ^[0-9]{4,5}$ && "$p" -ge 1024 && "$p" -le 65535 ]] || die "ports must be numeric 1024..65535"
done
reserved=("${SHARED_STACK_PORTS[@]}")
if [[ -f infra/local/.env ]]; then  # read ONLY the two port keys; never the credentials
  while IFS='=' read -r k v; do
    [[ "$k" == POSTGRES_HOST_PORT || "$k" == REVENUEOS_GATE_PG_PORT ]] && [[ "$v" =~ ^[0-9]+$ ]] && reserved+=("$v")
  done < <(grep -E '^(POSTGRES_HOST_PORT|REVENUEOS_GATE_PG_PORT)=' infra/local/.env || true)
fi
for p in "$PG_PORT" "$API_PORT" "$FAULTY_PORT"; do
  for r in "${reserved[@]}"; do [[ "$p" != "$r" ]] || die "refusing port $p (dev/gate stack or dev/gate API port)"; done
done
[[ "$PG_PORT" != "$API_PORT" && "$PG_PORT" != "$FAULTY_PORT" && "$API_PORT" != "$FAULTY_PORT" ]] || die "ports must differ"
case "${REVENUEOS_ENV:-test}" in local|test) ;; *) die "REVENUEOS_ENV must be local or test" ;; esac
if [[ -n "${CI:-}" || -n "${GITHUB_ACTIONS:-}" ]]; then  # CI allowance (see the header): all four must hold
  [[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] \
    || die "refusing in CI: only an ephemeral GitHub-hosted runner is allowed (GITHUB_ACTIONS=true, RUNNER_ENVIRONMENT=github-hosted; got GITHUB_ACTIONS='${GITHUB_ACTIONS:-}', RUNNER_ENVIRONMENT='${RUNNER_ENVIRONMENT:-}')"
  [[ "${REVENUEOS_FI_ALLOW_CI:-}" == 1 ]] || die "refusing in CI without REVENUEOS_FI_ALLOW_CI=1"
  [[ "$PROJECT" == revenueos-fi ]] || die "refusing in CI: project must be exactly revenueos-fi (got '$PROJECT')"
fi

STATE="$ROOT/build/fi/$PROJECT"
ENVF="$STATE/compose.env"
VOLUME="${PROJECT}_pgdata"
BASE=infra/local/docker-compose.yml
OVERRIDE=tests/fixtures/fi/docker-compose.fi.yml
SELF="$ROOT/tests/fixtures/fi_stack.sh"
SELF_ARGS=(--project "$PROJECT" --pg-port "$PG_PORT" --api-port "$API_PORT" --faulty-port "$FAULTY_PORT")
API_URL="http://127.0.0.1:$API_PORT"
FAULTY_URL="http://127.0.0.1:$FAULTY_PORT"

compose() { docker compose -p "$PROJECT" -f "$BASE" -f "$OVERRIDE" --env-file "$ENVF" "$@"; }
cfg() { sed -n "s/^$1=//p" "$ENVF"; }
url() { printf 'postgresql://%s:%s@127.0.0.1:%s/%s' "$1" "$2" "$PG_PORT" "$3"; }

need_state() { [[ -f "$ENVF" ]] || die "no stack state for $PROJECT (run: $0 ${SELF_ARGS[*]} up)"; }

# Exports the variables the platform commands expect (as infra/local/run-with-env.sh would), for this stack.
stack_env() {
  export REVENUEOS_ENV=test COMPOSE_PROJECT_NAME="$PROJECT"
  export REVENUEOS_COMPOSE_FILE="$BASE" REVENUEOS_COMPOSE_ENV_FILE="$ENVF"
  export REVENUEOS_OWNER_USER="$(cfg REVENUEOS_OWNER_USER)" REVENUEOS_APP_USER="$(cfg REVENUEOS_APP_USER)"
  export REVENUEOS_DB="$(cfg REVENUEOS_DB)" REVENUEOS_TEST_DB="$(cfg REVENUEOS_TEST_DB)"
  export REVENUEOS_MIGRATION_DB_ROLE="$REVENUEOS_OWNER_USER"
  export REVENUEOS_FI_PROJECT="$PROJECT" REVENUEOS_FI_PG_PORT="$PG_PORT"
}
app_url() { url "$(cfg REVENUEOS_APP_USER)" "$(cfg REVENUEOS_APP_PASSWORD)" "$(cfg REVENUEOS_TEST_DB)"; }
mig_url() { url "$(cfg REVENUEOS_OWNER_USER)" "$(cfg REVENUEOS_OWNER_PASSWORD)" "$(cfg REVENUEOS_TEST_DB)"; }
relay_url() { url revenueos_relay "$(cfg REVENUEOS_RELAY_PASSWORD)" "$(cfg REVENUEOS_TEST_DB)"; }
purge_url() { url revenueos_purge "$(cfg REVENUEOS_PURGE_PASSWORD)" "$(cfg REVENUEOS_TEST_DB)"; }
insp_url() { url revenueos_qa_inspector "$(cfg REVENUEOS_INSPECTOR_PASSWORD)" "$(cfg REVENUEOS_TEST_DB)"; }

# S02 operator steps A and B (D-26, D-37; infra/local/s02-operator.sh), as the operator runs them: superuser
# over the container's Unix socket, outside the test process. $1 = before-migration | after-migration.
# The two passwords and the database name exist only in the environment of this one command.
s02_operator() {
  local relay_pw purge_pw
  relay_pw="$(cfg REVENUEOS_RELAY_PASSWORD)"; purge_pw="$(cfg REVENUEOS_PURGE_PASSWORD)"
  [[ -n "$relay_pw" && -n "$purge_pw" ]] || die "the S02 role passwords are missing from $ENVF (stack created before S02? run down, then up)"
  REVENUEOS_RELAY_PASSWORD="$relay_pw" REVENUEOS_PURGE_PASSWORD="$purge_pw" \
    REVENUEOS_OPERATOR_DB="$REVENUEOS_TEST_DB" infra/local/s02-operator.sh "$1"
}
s03_operator() { # $1 = before-migration | after-migration (infra/local/s03-operator.sh, D-53)
  local monitor_pw=""
  if [[ "$1" == before-migration ]]; then
    monitor_pw="$(cfg REVENUEOS_MONITOR_PASSWORD)"
    [[ -n "$monitor_pw" ]] || die "the monitor password is missing from $ENVF (stack created before S03? run down, then up)"
  fi
  REVENUEOS_MONITOR_PASSWORD="$monitor_pw" REVENUEOS_OPERATOR_DB="$REVENUEOS_TEST_DB" infra/local/s03-operator.sh "$1"
}
s04_operator() { # $1 = before-migration | after-migration (infra/local/s04-operator.sh, D-61)
  local agent_pw=""
  if [[ "$1" == before-migration ]]; then
    agent_pw="$(cfg REVENUEOS_AGENT_PASSWORD)"
    [[ -n "$agent_pw" ]] || die "the agent password is missing from $ENVF (stack created before S04? run down, then up)"
  fi
  REVENUEOS_AGENT_PASSWORD="$agent_pw" REVENUEOS_OPERATOR_DB="$REVENUEOS_TEST_DB" infra/local/s04-operator.sh "$1"
}

wait_pg() {
  local cid
  for _ in $(seq 1 120); do
    cid="$(compose ps -q postgres 2>/dev/null || true)"
    if [[ -n "$cid" && "$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null)" == healthy ]]; then return 0; fi
    sleep 1
  done
  die "PostgreSQL of $PROJECT not healthy after 120 s"
}

wait_ready() { # $1 url, $2 pid
  for _ in $(seq 1 120); do
    kill -0 "$2" 2>/dev/null || return 1
    if python3 -I -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('$1/health/ready', timeout=2).status == 200 else 1)" 2>/dev/null; then
      return 0
    fi
    sleep 0.5
  done
  return 1
}

# $1 = name (api|faulty), $2 = port, $3 = fault point or ""
start_api() {
  local name="$1" port="$2" fault="$3" pid
  local -a envs=(PATH="$PATH" HOME="${HOME:-/root}" LANG="${LANG:-C.UTF-8}" REVENUEOS_ENV=test
    REVENUEOS_APP_DATABASE_URL="$(app_url)" REVENUEOS_MIGRATION_DB_ROLE="$(cfg REVENUEOS_OWNER_USER)"
    REVENUEOS_API_HOST=127.0.0.1 REVENUEOS_API_PORT="$port" REVENUEOS_DB_POOL_SIZE=1)
  [[ -n "$fault" ]] && envs+=(REVENUEOS_FAULT_INJECT="$fault")
  if python3 -I -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$port)) else 1)"; then :; else
    die "port $port already in use; refusing to start the $name API"
  fi
  setsid env -i "${envs[@]}" "$ROOT/.venv/bin/revenueos-api" >>"$STATE/$name.log" 2>&1 </dev/null &
  pid=$!
  echo "$pid" >"$STATE/$name.pid"
  wait_ready "http://127.0.0.1:$port" "$pid" || { tail -n 20 "$STATE/$name.log" >&2; die "$name API not ready on $port"; }
  log "$name API ready on 127.0.0.1:$port (pid $pid${fault:+, REVENUEOS_FAULT_INJECT=$fault})"
}

stop_api() { # $1 name
  local f="$STATE/$1.pid" pid
  [[ -f "$f" ]] || return 0
  pid="$(cat "$f")"
  if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    for _ in $(seq 1 100); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
    kill -0 "$pid" 2>/dev/null && { kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true; }
  fi
  rm -f "$f"
}

# Q-100 (SRQ-3) operator step (Q-84 (PROBE-01): probe_ prefix, this test database only, dropped in teardown). Runs as the
# bootstrap superuser over the container's Unix socket. $1 = create | drop.
#   probe_app (LOGIN) -> probe_a -> probe_b -> probe_su (NOLOGIN SUPERUSER)          : must be REFUSED (db_role)
#   probe_app_ctl (LOGIN) -> probe_a_ctl -> probe_b_ctl   (chain broken before probe_su): still refused, because
#                                                          the API refuses ANY role membership (role_membership)
#   probe_app_free (LOGIN, no membership: chain broken at the first link)               : positive control, boots
# The login roles reuse this stack's throwaway inspector password and get CONNECT on the test DB only.
# Nothing is granted to revenueos_app.
probe_chain() {
  PROBE_PW="$(cfg REVENUEOS_INSPECTOR_PASSWORD)" compose exec -T -e PROBE_PW -e ACTION="$1" postgres bash -s <<'IN_CONTAINER'
set -euo pipefail
: "${POSTGRES_USER:?}" "${REVENUEOS_DB:?}" "${REVENUEOS_TEST_DB:?}" "${PROBE_PW:?}" "${ACTION:?}"
[[ "$REVENUEOS_TEST_DB" =~ ^[a-z_][a-z0-9_]*_test$ && "$REVENUEOS_TEST_DB" != "$REVENUEOS_DB" ]] || { echo "refusing: not a *_test DB" >&2; exit 1; }
[[ -z "${PGHOST:-}" ]] || { echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; }
if [[ "$ACTION" == drop ]]; then
  psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM %I', :'test_db', rolname) FROM pg_roles
 WHERE rolname IN ('probe_app', 'probe_app_ctl', 'probe_app_free') \gexec
DROP ROLE IF EXISTS probe_app, probe_app_ctl, probe_app_free, probe_a, probe_a_ctl, probe_b, probe_b_ctl, probe_su;
SQL
  printf 'probe_roles_remaining=%s\n' "$(psql -X -A -t --username "$POSTGRES_USER" --dbname postgres \
    -c "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'probe\_%'")"
  exit 0
fi
psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres -v test_db="$REVENUEOS_TEST_DB" -v db="$REVENUEOS_DB" <<'SQL'
\getenv pw PROBE_PW
SELECT format('REVOKE ALL ON DATABASE %I FROM %I', :'test_db', rolname) FROM pg_roles
 WHERE rolname IN ('probe_app', 'probe_app_ctl', 'probe_app_free') \gexec
DROP ROLE IF EXISTS probe_app, probe_app_ctl, probe_app_free, probe_a, probe_a_ctl, probe_b, probe_b_ctl, probe_su;
CREATE ROLE probe_su NOLOGIN SUPERUSER;
CREATE ROLE probe_b NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE probe_a NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE probe_b_ctl NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE probe_a_ctl NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
SELECT format('CREATE ROLE probe_app LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION', :'pw') \gexec
SELECT format('CREATE ROLE probe_app_ctl LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION', :'pw') \gexec
SELECT format('CREATE ROLE probe_app_free LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION', :'pw') \gexec
GRANT probe_su TO probe_b;
GRANT probe_b TO probe_a;
GRANT probe_a TO probe_app;
GRANT probe_b_ctl TO probe_a_ctl;
GRANT probe_a_ctl TO probe_app_ctl;
GRANT CONNECT ON DATABASE :"test_db" TO probe_app, probe_app_ctl, probe_app_free;
REVOKE ALL ON DATABASE :"db" FROM probe_app, probe_app_ctl, probe_app_free;
REVOKE ALL ON DATABASE postgres FROM probe_app, probe_app_ctl, probe_app_free;
SQL
psql -X -A -F '|' --username "$POSTGRES_USER" --dbname postgres <<'SQL'
SELECT r.rolname, r.rolsuper, r.rolcanlogin,
       (SELECT string_agg(g.rolname, ',') FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid WHERE m.member = r.oid)
  FROM pg_roles r WHERE r.rolname LIKE 'probe\_%' ORDER BY 1;
SQL
IN_CONTAINER
}

probe_drop_verify() {
  local out remaining
  out="$(probe_chain drop)" || { echo "fi_stack: probe-role teardown FAILED" >&2; return 1; }
  remaining="$(sed -n 's/^probe_roles_remaining=\([0-9]*\)$/\1/p' <<<"$out" | tail -n1)"
  log "probe-role teardown: probe_roles_remaining=${remaining:-unknown}"
  [[ "$remaining" == 0 ]]
}

pg_running() { [[ -n "$(compose ps -q --status running postgres 2>/dev/null || true)" ]]; }

case "$CMD" in
  up)
    command -v docker >/dev/null && docker info >/dev/null 2>&1 || die "docker daemon not reachable"
    [[ -x .venv/bin/revenueos-api && -x .venv/bin/revenueos-migrate && -x .venv/bin/revenueos-seed ]] || die "root .venv incomplete (make bootstrap)"
    if docker ps -a --filter "label=com.docker.compose.project=$PROJECT" -q | grep -q .; then
      die "project $PROJECT already has containers; run '$0 ${SELF_ARGS[*]} down' first"
    fi
    docker volume inspect "$VOLUME" >/dev/null 2>&1 && die "volume $VOLUME already exists; run '$0 ${SELF_ARGS[*]} down' first"
    mkdir -p "$STATE"; chmod 700 "$STATE"
    rm -f "$STATE"/*.log "$STATE"/*.pid
    pw() { python3 -I -c 'import secrets; print("fi-" + secrets.token_hex(20))'; }
    # Every password is generated and checked BEFORE the file is written: inside a heredoc a failing $(pw)
    # would not stop the script, it would silently leave an empty password.
    declare -A gen=()
    for name in SUPERUSER OWNER APP INSPECTOR RELAY PURGE MONITOR AGENT; do
      value="$(pw)" || die "password generation failed ($name)"
      [[ "$value" =~ ^fi-[0-9a-f]{40}$ ]] || die "generated password for $name has the wrong form"
      gen[$name]="$value"
    done
    unset value
    [[ "$(printf '%s\n' "${gen[@]}" | sort -u | wc -l)" == 8 ]] || die "generated passwords are not distinct"
    ( umask 077
      cat >"$ENVF" <<EOF
# Throwaway credentials for the disposable $PROJECT stack (tests/fixtures/fi_stack.sh). Never commit.
REVENUEOS_ENV=local
POSTGRES_HOST_PORT=$PG_PORT
REVENUEOS_FI_PG_PORT=$PG_PORT
REVENUEOS_FI_VOLUME=$VOLUME
POSTGRES_SUPERUSER=revenueos_local_superuser
POSTGRES_SUPERUSER_PASSWORD=${gen[SUPERUSER]}
REVENUEOS_OWNER_USER=revenueos_owner
REVENUEOS_OWNER_PASSWORD=${gen[OWNER]}
REVENUEOS_APP_USER=revenueos_app
REVENUEOS_APP_PASSWORD=${gen[APP]}
REVENUEOS_INSPECTOR_PASSWORD=${gen[INSPECTOR]}
REVENUEOS_RELAY_PASSWORD=${gen[RELAY]}
REVENUEOS_PURGE_PASSWORD=${gen[PURGE]}
REVENUEOS_MONITOR_PASSWORD=${gen[MONITOR]}
REVENUEOS_AGENT_PASSWORD=${gen[AGENT]}
REVENUEOS_DB=revenueos
REVENUEOS_TEST_DB=revenueos_test
EOF
    )
    unset gen
    log "1. PostgreSQL: project $PROJECT, 127.0.0.1:$PG_PORT, named volume $VOLUME"
    compose up -d --wait --wait-timeout 180 postgres
    stack_env
    log "2. S02 step A (relay and purge roles), monitor and agent role, migrate (owner role, migration URL only), S02 step B, catalog"
    s02_operator before-migration
    s03_operator before-migration
    s04_operator before-migration
    REVENUEOS_MIGRATION_DATABASE_URL="$(mig_url)" .venv/bin/revenueos-migrate upgrade head
    s02_operator after-migration
    s03_operator after-migration
    s04_operator after-migration
    log "3. seed"
    REVENUEOS_MIGRATION_DATABASE_URL="$(mig_url)" .venv/bin/revenueos-seed --env-file "$STATE/seed.env" >/dev/null
    log "4. inspector (Q-61 (ADR-Q2) operator step, Unix socket)"
    REVENUEOS_INSPECTOR_PASSWORD="$(cfg REVENUEOS_INSPECTOR_PASSWORD)" tests/fixtures/create_inspector_role.sh
    log "5. Q-100 (SRQ-3) probe chain (Q-84 (PROBE-01) operator step, Unix socket)"
    probe_chain create
    log "6. APIs"
    start_api api "$API_PORT" ""
    start_api faulty "$FAULTY_PORT" after_goal_insert
    log "up: $PROJECT ready (state $STATE; credentials are throwaway and stay in that mode-600 file)"
    ;;
  run)
    need_state
    [[ "${1:-}" == "--" ]] && shift
    (($#)) || die "usage: $0 run -- CMD..."
    stack_env
    export REVENUEOS_APP_DATABASE_URL="$(app_url)" REVENUEOS_INSPECTOR_DATABASE_URL="$(insp_url)"
    export REVENUEOS_RELAY_DATABASE_URL="$(relay_url)" REVENUEOS_PURGE_DATABASE_URL="$(purge_url)"
    export REVENUEOS_MIGRATION_DATABASE_URL="$(mig_url)"
    export REVENUEOS_PG_STOP_CMD="$SELF ${SELF_ARGS[*]} pg-stop"
    export REVENUEOS_PG_START_CMD="$SELF ${SELF_ARGS[*]} pg-start"
    export REVENUEOS_RESTART_CMD="$SELF ${SELF_ARGS[*]} restart"
    # Destructive S02 rows: a second, empty cluster of their own (project $PROJECT-s02), never this one.
    export REVENUEOS_S02_SCRATCH_CMD="$ROOT/tests/fixtures/s02_scratch.sh"
    # The product's own commands (S02-T5, S03-T4 to T6); the tests start them as processes, with their own strings.
    export REVENUEOS_RELAY_RUN_CMD="$ROOT/.venv/bin/revenueos-relay" REVENUEOS_PURGE_RUN_CMD="$ROOT/.venv/bin/revenueos-purge"
    export REVENUEOS_WORKFLOW_WORKER_RUN_CMD="$ROOT/.venv/bin/revenueos-workflow-worker"
    export REVENUEOS_ACTIVITY_WORKER_RUN_CMD="$ROOT/.venv/bin/revenueos-activity-worker"
    export REVENUEOS_MONITOR_RUN_CMD="$ROOT/.venv/bin/revenueos-monitor"
    export REVENUEOS_AGENT_WORKER_RUN_CMD="$ROOT/.venv/bin/revenueos-agent-worker"
    exec tests/fixtures/qa_gate_env.sh --seed-env "$STATE/seed.env" --api-url "$API_URL" --faulty-url "$FAULTY_URL" \
      --api-log "$STATE/api.log" --api-pid "$(cat "$STATE/api.pid")" --no-seed-cmd -- "$@"
    ;;
  pg-stop)
    need_state
    log "pg-stop: $PROJECT"
    compose stop postgres >/dev/null 2>&1
    ;;
  pg-start)
    need_state
    log "pg-start: $PROJECT"
    compose start postgres >/dev/null 2>&1
    wait_pg
    ;;
  restart)
    need_state
    log "restart: APIs + PostgreSQL of $PROJECT"
    stop_api api; stop_api faulty
    compose stop postgres >/dev/null 2>&1
    compose start postgres >/dev/null 2>&1
    wait_pg
    start_api api "$API_PORT" ""
    start_api faulty "$FAULTY_PORT" after_goal_insert
    ;;
  status)
    need_state
    echo "project=$PROJECT pg_port=$PG_PORT api=$API_URL faulty=$FAULTY_URL volume=$VOLUME"
    compose ps
    for n in api faulty; do [[ -f "$STATE/$n.pid" ]] && echo "$n pid $(cat "$STATE/$n.pid")"; done
    docker volume inspect -f '{{.Name}} {{.Labels}}' "$VOLUME" 2>/dev/null || echo "volume $VOLUME: absent"
    ;;
  down)
    rc=0
    if [[ -f "$ENVF" ]]; then
      stop_api api; stop_api faulty
      if pg_running; then probe_drop_verify || rc=1; fi
      compose down --remove-orphans
    fi
    # A test run that was killed may have left the scratch clusters of the S02 and S03 rows behind.
    for slot in "" w10; do
      REVENUEOS_FI_PROJECT="$PROJECT" REVENUEOS_S02_SCRATCH_SLOT="$slot" tests/fixtures/s02_scratch.sh down >&2 || rc=1
    done
    if docker volume inspect "$VOLUME" >/dev/null 2>&1; then
      label="$(docker volume inspect -f '{{index .Labels "com.docker.compose.project"}}' "$VOLUME")"
      [[ "$label" == "$PROJECT" && "$VOLUME" == revenueos-fi* ]] || die "volume $VOLUME is not owned by $PROJECT (label '$label'); not removed"
      docker volume rm "$VOLUME" >/dev/null
    fi
    left_c="$(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" -q | wc -l)"
    left_v="$(docker volume ls -q --filter "name=^${VOLUME}\$" | wc -l)"
    [[ "$left_c" == 0 && "$left_v" == 0 ]] || { echo "fi_stack: teardown incomplete: containers=$left_c volumes=$left_v" >&2; rc=1; }
    [[ -d "$STATE" ]] && { [[ -f "$ENVF" ]] && shred -u "$ENVF" 2>/dev/null; rm -rf "$STATE"; }
    log "down: $PROJECT removed (containers=$left_c, volume $VOLUME present=$left_v)"
    exit "$rc"
    ;;
esac
