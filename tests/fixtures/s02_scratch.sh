#!/usr/bin/env bash
# Revenue OS: a second, EMPTY throwaway PostgreSQL cluster for the destructive S02 rows (QA-owned test fixture):
# S02-SEC-12, -14, -15 and the mutation half (MUT) of S02-SEC-01, -04, -05, -06, -11. They need blank databases,
# missing roles, dropped policies and dropped constraints, so they must never run on a stack that others use.
#
#   REVENUEOS_FI_PROJECT=revenueos-fi[-x] tests/fixtures/s02_scratch.sh COMMAND
#
# `fi_stack.sh run` exports REVENUEOS_S02_SCRATCH_CMD with this command; the test module runs `up` and, always, `down`.
#   up                        own compose project <REVENUEOS_FI_PROJECT>-s02, random localhost port, own named
#                             volume, fresh passwords (build/fi/<project>/compose.env, mode 600). No S02 role yet.
#   down                      remove the container and this one volume; verify nothing is left.
#   new DB [TEMPLATE]         create the scratch database DB (blank, or a copy of the scratch database TEMPLATE).
#   migrate DB upgrade|downgrade REVISION
#                             the real revenueos-migrate, as the owner role.
#   migrate-no-copy-policies DB
#                             upgrade to head from a scratch COPY of the package whose migration 0003 lacks the
#                             two m0003_backfill policies (S02-SEC-14). The repository is not changed.
#   seed DB ARGS...           the real revenueos-seed, as the owner role (tenants, set-tenant-status ID STATUS). Its output and exit code.
#   seed-without-gate DB ARGS...
#                             the same program, but every statement that takes an advisory lock is left out (mutation of SR-153). The last
#                             line on stderr says how many. The repository is not changed.
#   seed-killed gate|update DB ARGS...
#                             the same program, ended by SIGKILL: 2 s after it has asked for the gate, or after its UPDATE and before the
#                             commit. Exit code 137.
#   drop-s02-roles            remove the relay and purge roles from the whole cluster ("step A was never run").
#   step-a DB | step-b DB | check-events DB
#                             the real infra/local/s02-operator.sh, unchanged.
#   sql DB                    psql script on stdin, as the bootstrap superuser over the container's Unix socket (as the
#                             operator steps do). Set-up, mutation and evidence only. Tests never get this DSN.
#   monitor-before DB | monitor-after DB
#                             the real infra/local/s03-operator.sh, unchanged (S03). Every migration needs the first one.
#   agent-before DB | agent-after DB
#                             the real infra/local/s04-operator.sh, unchanged (S04). Every migration needs the first one.
#   unchecked-membership DB migrate|operator|operator-agent
#                             the migration and the steps monitor-before and agent-before from copies that do not look at
#                             role memberships (mutation of S03-SEC-04 and of its S04 counterpart).
#   drop-monitor-role         remove the monitor role from the whole cluster ("monitor-before was never run").
#   drop-agent-role           the same for the agent role.
#   temporal-up               the pinned Temporal dev server in the same project (S03): no UI, 127.0.0.1 only, own named
#                             volume, and the same random port for the life of the cluster. Prints host:port.
#   temporal-kill | temporal-start | temporal-pause | temporal-unpause
#                             SIGKILL and start again with its data; freeze the process and let it go on.
#   temporal-down             remove the server AND its volume ("the Temporal data is lost", W4b); temporal-up starts empty.
#   temporal-cli ARGS...      the `temporal` command inside the container (workflow reset, terminate, ...).
#   pg-kill | pg-start        SIGKILL to PostgreSQL of this cluster, and its start with WAL recovery (crash case K8).
#   inspector DB              the D-06 inspector role (same attributes as create_inspector_role.sh) for DB.
#   dsn app|relay|purge|monitor|agent|inspector DB
#                             print the connection string of a runtime role (never owner or superuser).
#
# REVENUEOS_S02_SCRATCH_SLOT=w10 names a second cluster, <REVENUEOS_FI_PROJECT>-s02-w10, for the one kill test that takes
# minutes (W10) and runs beside the others. No other value is accepted.
#
# Refusals before any Docker call: REVENUEOS_FI_PROJECT unset or not ^revenueos-fi(-[a-z0-9]+)*$; a database name
# other than ^s02_[a-z0-9_]{1,40}$; a reserved port (the dev and gate ports of fi_stack.sh, and the two port keys of
# infra/local/.env, the only keys read there): a random port is drawn again, a port named in
# REVENUEOS_S02_SCRATCH_PORT is refused; REVENUEOS_ENV other than local/test; any CI run that does not meet the same
# conditions as fi_stack.sh (GitHub-hosted runner, REVENUEOS_FI_ALLOW_CI=1, project exactly revenueos-fi).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
die() { echo "s02_scratch: $*" >&2; exit 2; }

PARENT="${REVENUEOS_FI_PROJECT:-}"
[[ "$PARENT" =~ ^revenueos-fi(-[a-z0-9]+)*$ ]] || die "REVENUEOS_FI_PROJECT must match ^revenueos-fi(-[a-z0-9]+)*\$"
[[ ! "$PARENT" =~ -s02(-|$) ]] || die "refusing project '$PARENT': a parent name has no -s02 segment (SR-104)"
case "${REVENUEOS_ENV:-test}" in local|test) ;; *) die "REVENUEOS_ENV must be local or test" ;; esac
if [[ -n "${CI:-}" || -n "${GITHUB_ACTIONS:-}" ]]; then
  [[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${REVENUEOS_FI_ALLOW_CI:-}" == 1 \
     && "$PARENT" == revenueos-fi ]] || die "refusing in CI (same conditions as fi_stack.sh)"
fi
. infra/local/test-ports.sh
reserved=("${SHARED_STACK_PORTS[@]}")
if [[ -f infra/local/.env ]]; then  # read ONLY the two port keys; never the credentials (as fi_stack.sh)
  while IFS='=' read -r k v; do
    [[ "$k" == POSTGRES_HOST_PORT || "$k" == REVENUEOS_GATE_PG_PORT ]] && [[ "$v" =~ ^[0-9]+$ ]] && reserved+=("$v")
  done < <(grep -E '^(POSTGRES_HOST_PORT|REVENUEOS_GATE_PG_PORT)=' infra/local/.env || true)
fi
usable_port() { # $1 port: a number in range that no dev or gate stack uses
  local r
  [[ "$1" =~ ^[0-9]{4,5}$ ]] && (($1 >= 1024 && $1 <= 65535)) || return 1
  for r in "${reserved[@]}"; do [[ "$1" != "$r" ]] || return 1; done
}
if [[ -n "${REVENUEOS_S02_SCRATCH_PORT+set}" ]]; then
  usable_port "$REVENUEOS_S02_SCRATCH_PORT" || die "refusing the port in REVENUEOS_S02_SCRATCH_PORT (not 1024..65535, or a dev/gate port)"
fi
# Compose lets the environment win over --env-file, and `fi_stack.sh run` exports its own port. Inherited, it would put
# this cluster on the parent's port (or volume). So every name that the env file below defines is dropped here.
unset POSTGRES_HOST_PORT REVENUEOS_FI_PG_PORT REVENUEOS_FI_VOLUME POSTGRES_SUPERUSER POSTGRES_SUPERUSER_PASSWORD \
  REVENUEOS_OWNER_USER REVENUEOS_OWNER_PASSWORD REVENUEOS_APP_USER REVENUEOS_APP_PASSWORD REVENUEOS_RELAY_PASSWORD \
  REVENUEOS_PURGE_PASSWORD REVENUEOS_MONITOR_PASSWORD REVENUEOS_AGENT_PASSWORD REVENUEOS_INSPECTOR_PASSWORD REVENUEOS_DB \
  REVENUEOS_TEST_DB REVENUEOS_FI_TEMPORAL_PORT
case "${REVENUEOS_S02_SCRATCH_SLOT:-}" in ""|w10) ;; *) die "REVENUEOS_S02_SCRATCH_SLOT must be unset or w10" ;; esac
PROJECT="$PARENT-s02${REVENUEOS_S02_SCRATCH_SLOT:+-$REVENUEOS_S02_SCRATCH_SLOT}"
STATE="$ROOT/build/fi/$PROJECT"
ENVF="$STATE/compose.env"
VOLUME="${PROJECT}_pgdata"
TEMPORAL_VOLUME="${VOLUME}_temporal"
BASE=infra/local/docker-compose.yml
compose() { docker compose -p "$PROJECT" -f "$BASE" -f tests/fixtures/fi/docker-compose.fi.yml --env-file "$ENVF" "$@"; }
cfg() { sed -n "s/^$1=//p" "$ENVF"; }
CMD="${1:-}"; (($#)) && shift
need_db() { [[ "${1:-}" =~ ^s02_[a-z0-9_]{1,40}$ ]] || die "database name must match ^s02_[a-z0-9_]{1,40}\$"; }
HEADER="# Throwaway credentials of $PROJECT (tests/fixtures/s02_scratch.sh). Never commit."
need_state() { # the state must be this script's own, not another stack's under the same name (SR-104)
  [[ -f "$ENVF" ]] || die "no scratch cluster for $PROJECT (run up)"
  [[ "$(head -n 1 "$ENVF")" == "$HEADER" ]] || die "the state of $PROJECT was not written by s02_scratch.sh"
}
super() { # $1 database; script on stdin
  compose exec -T postgres bash -c '[[ -z "${PGHOST:-}" ]] || exit 1
    exec psql -X -q -A -t -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:?}" --dbname "$1"' _ "$1"
}
url() { printf 'postgresql://%s:%s@127.0.0.1:%s/%s' "$1" "$2" "$(cfg POSTGRES_HOST_PORT)" "$3"; }
operator() { # $1 script, $2 step, $3 database; $4 folder of the script (default infra/local); each step gets only the passwords it sets
  local -a passwords=()
  local name
  case "$1/$2" in
    s02-operator.sh/*) for name in REVENUEOS_RELAY_PASSWORD REVENUEOS_PURGE_PASSWORD; do passwords+=("$name=$(cfg "$name")"); done ;;
    s03-operator.sh/before-migration) passwords=("REVENUEOS_MONITOR_PASSWORD=$(cfg REVENUEOS_MONITOR_PASSWORD)") ;;
    s04-operator.sh/before-migration) passwords=("REVENUEOS_AGENT_PASSWORD=$(cfg REVENUEOS_AGENT_PASSWORD)") ;;
  esac
  REVENUEOS_ENV=test COMPOSE_PROJECT_NAME="$PROJECT" REVENUEOS_COMPOSE_FILE="$BASE" REVENUEOS_COMPOSE_ENV_FILE="$ENVF" \
    REVENUEOS_DB=revenueos REVENUEOS_TEST_DB="$3" REVENUEOS_OPERATOR_DB="$3" env "${passwords[@]}" "${4:-infra/local}/$1" "$2"
}
remove_volume() { # $1 name: only a volume of this project
  local label
  docker volume inspect "$1" >/dev/null 2>&1 || return 0
  label="$(docker volume inspect -f '{{index .Labels "com.docker.compose.project"}}' "$1")"
  [[ "$label" == "$PROJECT" ]] || die "volume $1 is not owned by $PROJECT; not removed"
  docker volume rm "$1" >/dev/null
}
temporal() { compose --profile workflow "$@" >/dev/null 2>&1 || die "Temporal of $PROJECT: $1 failed"; }
as_owner() { # $1 database, $2 PYTHONPATH or "", then the arguments of python
  local dsn db="$1" path="$2"; shift 2
  dsn="$(url revenueos_owner "$(cfg REVENUEOS_OWNER_PASSWORD)" "$db")"
  env -i PATH="$PATH" HOME="${HOME:-/root}" LANG="${LANG:-C.UTF-8}" REVENUEOS_ENV=test PYTHONPATH="$path" PYTHONDONTWRITEBYTECODE=1 \
    REVENUEOS_MIGRATION_DATABASE_URL="$dsn" .venv/bin/python "$@"
}
migrate() { # $1 database, $2 PYTHONPATH or "", then the arguments
  local db="$1" path="$2"; shift 2
  as_owner "$db" "$path" -m revenueos_persistence.cli "$@"
}
WITHOUT_GATE='
import sys
from sqlalchemy import Engine, event
from revenueos_persistence import seed
left_out = 0
def leave_out(conn, cursor, statement, parameters, context, executemany):
    global left_out
    if "pg_advisory" not in statement:
        return statement, parameters
    left_out += 1
    return "SELECT 1", {}
event.listen(Engine, "before_cursor_execute", leave_out, retval=True)
code = seed.main(sys.argv[1:])
print(f"left out: {left_out}", file=sys.stderr)
sys.exit(code)
'
KILLED='
import os, signal, sys, threading
from sqlalchemy import Engine, event
from revenueos_persistence import seed
at = sys.argv.pop(1)
def kill(when):
    print(f"killed {when}", file=sys.stderr, flush=True)
    os.kill(os.getpid(), signal.SIGKILL)
def before(conn, cursor, statement, parameters, context, executemany):
    if at == "gate" and "pg_advisory" in statement:
        threading.Timer(2, kill, ["2 s after it asked for the gate"]).start()
def after(conn, cursor, statement, parameters, context, executemany):
    if at == "update" and statement.startswith("UPDATE tenants"):
        kill(f"after the UPDATE of {cursor.rowcount} row")
event.listen(Engine, "before_cursor_execute", before)
event.listen(Engine, "after_cursor_execute", after)
sys.exit(seed.main(sys.argv[1:]))
'

case "$CMD" in
  up)
    docker info >/dev/null 2>&1 || die "docker daemon not reachable"
    [[ -x .venv/bin/revenueos-migrate ]] || die "root .venv incomplete (make bootstrap)"
    [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")" ]] || die "$PROJECT exists; run down first"
    docker volume inspect "$VOLUME" >/dev/null 2>&1 && die "volume $VOLUME exists; run down first"
    docker volume inspect "$TEMPORAL_VOLUME" >/dev/null 2>&1 && die "volume $TEMPORAL_VOLUME exists; run down first"
    port="${REVENUEOS_S02_SCRATCH_PORT:-$(free_test_port "${reserved[@]}")}" && usable_port "$port" || die "no free port outside the reserved ones"
    temporal_port="$(free_test_port "$port" "${reserved[@]}")" || die "no free port for Temporal"
    declare -A gen=()
    for name in SUPERUSER OWNER APP RELAY PURGE MONITOR AGENT INSPECTOR; do
      value="$(python3 -I -c 'import secrets; print("fi-" + secrets.token_hex(20))')" || die "password generation failed ($name)"
      [[ "$value" =~ ^fi-[0-9a-f]{40}$ ]] || die "generated password for $name has the wrong form"
      gen[$name]="$value"
    done
    mkdir -p "$STATE"; chmod 700 "$STATE"
    ( umask 077
      cat >"$ENVF" <<EOF
$HEADER
POSTGRES_HOST_PORT=$port
REVENUEOS_FI_PG_PORT=$port
REVENUEOS_FI_VOLUME=$VOLUME
REVENUEOS_FI_TEMPORAL_PORT=$temporal_port
POSTGRES_SUPERUSER=revenueos_local_superuser
POSTGRES_SUPERUSER_PASSWORD=${gen[SUPERUSER]}
REVENUEOS_OWNER_USER=revenueos_owner
REVENUEOS_OWNER_PASSWORD=${gen[OWNER]}
REVENUEOS_APP_USER=revenueos_app
REVENUEOS_APP_PASSWORD=${gen[APP]}
REVENUEOS_RELAY_PASSWORD=${gen[RELAY]}
REVENUEOS_PURGE_PASSWORD=${gen[PURGE]}
REVENUEOS_MONITOR_PASSWORD=${gen[MONITOR]}
REVENUEOS_AGENT_PASSWORD=${gen[AGENT]}
REVENUEOS_INSPECTOR_PASSWORD=${gen[INSPECTOR]}
REVENUEOS_DB=revenueos
REVENUEOS_TEST_DB=revenueos_test
EOF
    )
    unset gen value
    compose up -d --wait --wait-timeout 180 postgres >/dev/null 2>&1 || die "PostgreSQL of $PROJECT did not start"
    echo "s02_scratch: $PROJECT ready on 127.0.0.1:$port"
    ;;
  down)
    if [[ -f "$ENVF" ]]; then need_state; compose --profile workflow down --remove-orphans >/dev/null 2>&1 || true; fi
    remove_volume "$VOLUME"; remove_volume "$TEMPORAL_VOLUME"
    left="$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" | wc -l)"
    left_v="$(docker volume ls -q --filter "name=^${VOLUME}(_temporal)?\$" | wc -l)"
    [[ -f "$ENVF" ]] && { shred -u "$ENVF" 2>/dev/null || true; }
    rm -rf "$STATE"
    echo "s02_scratch: down $PROJECT containers=$left volumes=$left_v"
    [[ "$left" == 0 && "$left_v" == 0 ]]
    ;;
  new)
    need_db "${1:-}"; need_state
    template=revenueos_test
    if [[ -n "${2:-}" ]]; then need_db "$2"; template="$2"; fi
    # Object, schema and default privileges come with the template; database privileges do not.
    super postgres <<EOF
CREATE DATABASE $1 OWNER revenueos_owner TEMPLATE $template;
REVOKE ALL ON DATABASE $1 FROM PUBLIC;
GRANT CONNECT ON DATABASE $1 TO revenueos_app;
SELECT format('GRANT CONNECT ON DATABASE $1 TO %I', rolname) FROM pg_roles WHERE rolname IN ('revenueos_relay', 'revenueos_purge', 'revenueos_monitor', 'revenueos_agent') \gexec
EOF
    ;;
  migrate)
    need_db "${1:-}"; need_state
    [[ "${2:-}" == upgrade || "${2:-}" == downgrade ]] && [[ "${3:-}" =~ ^[a-z0-9_]+$ ]] || die "usage: migrate DB upgrade|downgrade REVISION"
    migrate "$1" "" "$2" "$3"
    ;;
  seed|seed-without-gate)
    need_db "${1:-}"; need_state
    db="$1"; shift
    if [[ "$CMD" == seed ]]; then as_owner "$db" "" -m revenueos_persistence.seed "$@"; else as_owner "$db" "" -c "$WITHOUT_GATE" "$@"; fi
    ;;
  seed-killed)
    [[ "${1:-}" == gate || "${1:-}" == update ]] || die "usage: seed-killed gate|update DB ARGS..."
    need_db "${2:-}"; need_state
    at="$1" db="$2"; shift 2
    as_owner "$db" "" -c "$KILLED" "$at" "$@"
    ;;
  migrate-no-copy-policies)
    need_db "${1:-}"; need_state
    copy="$(mktemp -d "$STATE/copy.XXXXXX")"; trap 'rm -rf "$copy"' EXIT
    cp -r packages/persistence/src/revenueos_persistence "$copy/"
    file="$copy/revenueos_persistence/migrations/versions/0003_s02_events.py"
    sed -i '/^    x("\(CREATE\|DROP\) POLICY m0003_backfill ON /d' "$file"
    removed="$(diff packages/persistence/src/revenueos_persistence/migrations/versions/0003_s02_events.py "$file" | grep -c '^<' || true)"
    [[ "$removed" == 4 ]] || die "expected to remove 4 statements from the copy, removed $removed: migration 0003 changed, review this fixture"
    migrate "$1" "$copy" upgrade head
    ;;
  unchecked-membership) # MUT of S03-SEC-04 and its S04 counterpart: the refusals from copies that do not look at pg_auth_members any more
    need_db "${1:-}"; need_state
    case "${2:-}" in migrate|operator|operator-agent) ;; *) die "usage: unchecked-membership DB migrate|operator|operator-agent" ;; esac
    copy="$(mktemp -d "$STATE/copy.XXXXXX")"; trap 'rm -rf "$copy"' EXIT
    mkdir -p "$copy/infra/local"
    cp -r packages/persistence/src/revenueos_persistence "$copy/"
    cp infra/local/s03-operator.sh infra/local/s04-operator.sh infra/local/rotate_local_passwords.py "$copy/infra/local/"
    # The migration has two layers that see a membership (roles.py and role_catalog.py): both must go, one alone still refuses.
    sed -i 's/facts\.get("member\(ship\)\?s") != 0/False/' "$copy/revenueos_persistence/roles.py"
    sed -i 's/(SELECT count(\*) FROM pg_auth_members m WHERE m\.member = r\.oid OR m\.roleid = r\.oid) AS memberships/0 AS memberships/' \
      "$copy/revenueos_persistence/role_catalog.py"
    sed -i 's/FROM pg_auth_members m WHERE r\.oid IN (m\.member, m\.roleid)$/& AND false/' "$copy/infra/local/s03-operator.sh" "$copy/infra/local/s04-operator.sh"
    for pair in "packages/persistence/src/revenueos_persistence/roles.py 2" "packages/persistence/src/revenueos_persistence/role_catalog.py 1" \
                "infra/local/s03-operator.sh 1" "infra/local/s04-operator.sh 1"; do
      file="${pair% *}"; changed="$(diff "$file" "$copy/${file#packages/persistence/src/}" | grep -c '^<' || true)"
      [[ "$changed" == "${pair##* }" ]] || die "$file: changed $changed lines of the copy, expected ${pair##* }: review this fixture"
    done
    case "$2" in
      migrate) migrate "$1" "$copy" upgrade head ;;
      operator) operator s03-operator.sh before-migration "$1" "$copy/infra/local" ;;
      operator-agent) operator s04-operator.sh before-migration "$1" "$copy/infra/local" ;;
    esac
    ;;
  drop-s02-roles|drop-monitor-role|drop-agent-role)
    need_state
    case "$CMD" in
      drop-s02-roles) roles="'revenueos_relay', 'revenueos_purge'" ;;
      drop-monitor-role) roles="'revenueos_monitor'" ;;
      drop-agent-role) roles="'revenueos_agent'" ;;
    esac
    dbs="$(super postgres <<<"SELECT datname FROM pg_database WHERE datallowconn AND datname <> 'template1' ORDER BY 1")"
    for db in $dbs; do
      super "$db" <<<"SELECT format('DROP OWNED BY %I', rolname) FROM pg_roles WHERE rolname IN ($roles) \\gexec"
    done
    super postgres <<<"DROP ROLE IF EXISTS ${roles//\'/};"
    ;;
  step-a) need_db "${1:-}"; need_state; operator s02-operator.sh before-migration "$1" ;;
  step-b) need_db "${1:-}"; need_state; operator s02-operator.sh after-migration "$1" ;;
  check-events) need_db "${1:-}"; need_state; operator s02-operator.sh check-events "$1" ;;
  monitor-before) need_db "${1:-}"; need_state; operator s03-operator.sh before-migration "$1" ;;
  monitor-after) need_db "${1:-}"; need_state; operator s03-operator.sh after-migration "$1" ;;
  agent-before) need_db "${1:-}"; need_state; operator s04-operator.sh before-migration "$1" ;;
  agent-after) need_db "${1:-}"; need_state; operator s04-operator.sh after-migration "$1" ;;
  temporal-up)
    need_state
    docker volume inspect "$TEMPORAL_VOLUME" >/dev/null 2>&1 && die "Temporal of $PROJECT exists; run temporal-down first"
    temporal up -d --wait --wait-timeout 120 temporal
    echo "127.0.0.1:$(cfg REVENUEOS_FI_TEMPORAL_PORT)"
    ;;
  temporal-kill) need_state; temporal kill -s SIGKILL temporal ;;
  temporal-start) need_state; temporal up -d --no-recreate --wait --wait-timeout 120 temporal ;;
  temporal-pause) need_state; temporal pause temporal ;;
  temporal-unpause) need_state; temporal unpause temporal ;;
  temporal-down) need_state; temporal rm -s -f temporal; remove_volume "$TEMPORAL_VOLUME" ;;
  temporal-cli) need_state; compose --profile workflow exec -T temporal temporal "$@" --address 127.0.0.1:7233 ;;
  pg-kill) need_state; compose kill -s SIGKILL postgres >/dev/null 2>&1 || die "PostgreSQL of $PROJECT not killed" ;;
  pg-start) need_state; compose up -d --wait --wait-timeout 180 postgres >/dev/null 2>&1 || die "PostgreSQL of $PROJECT did not start" ;;
  inspector) # the password passes on stdin, never on a command line
    need_db "${1:-}"; need_state
    super "$1" <<EOF
SET password_encryption = 'scram-sha-256';
SELECT 'CREATE ROLE revenueos_qa_inspector' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_qa_inspector') \gexec
ALTER ROLE revenueos_qa_inspector LOGIN PASSWORD '$(cfg REVENUEOS_INSPECTOR_PASSWORD)'
  NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;
ALTER ROLE revenueos_qa_inspector SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE $1 TO revenueos_qa_inspector;
GRANT USAGE ON SCHEMA public TO revenueos_qa_inspector;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO revenueos_qa_inspector;
EOF
    ;;
  sql) need_db "${1:-}"; need_state; super "$1" ;;
  dsn)
    need_db "${2:-}"; need_state
    case "${1:-}" in
      app) url revenueos_app "$(cfg REVENUEOS_APP_PASSWORD)" "$2" ;;
      relay) url revenueos_relay "$(cfg REVENUEOS_RELAY_PASSWORD)" "$2" ;;
      purge) url revenueos_purge "$(cfg REVENUEOS_PURGE_PASSWORD)" "$2" ;;
      monitor) url revenueos_monitor "$(cfg REVENUEOS_MONITOR_PASSWORD)" "$2" ;;
      agent) url revenueos_agent "$(cfg REVENUEOS_AGENT_PASSWORD)" "$2" ;;
      inspector) url revenueos_qa_inspector "$(cfg REVENUEOS_INSPECTOR_PASSWORD)" "$2" ;;
      *) die "dsn: only app, relay, purge, monitor, agent or inspector" ;;
    esac
    ;;
  *) die "unknown command '${CMD}' (see the header)" ;;
esac
