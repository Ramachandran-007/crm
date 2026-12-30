#!/usr/bin/env bash
# Revenue OS — run one command with the LOCAL stack's environment (ROS-001). Used by the Makefile.
#
#   infra/local/run-with-env.sh [--stack local|gate] [--db dev|test] [--profile local|test]
#                               [--dsns LIST] [--] COMMAND [ARGS...]
#   infra/local/run-with-env.sh [--stack local|gate] compose [DOCKER COMPOSE ARGS...]
#   infra/local/run-with-env.sh [--stack local|gate] check-folder
#
# Database URLs, named by ROLE, never by environment: three from S01 (S01-ratified §8.2), two from
# S02 (S02-ratified §5, D-27), one from S03 (S03-ratified §2, D-53) and one from S04 (S04-ratified §2.1, D-61):
#   REVENUEOS_APP_DATABASE_URL        revenueos_app          (API / workers / app-role tests)
#   REVENUEOS_MIGRATION_DATABASE_URL  revenueos_owner        (ONLY revenueos-migrate / revenueos-seed)
#   REVENUEOS_INSPECTOR_DATABASE_URL  revenueos_qa_inspector (test-only read role, D-06)
#   REVENUEOS_RELAY_DATABASE_URL      revenueos_relay        (ONLY the relay process)
#   REVENUEOS_PURGE_DATABASE_URL      revenueos_purge        (ONLY the purge command)
#   REVENUEOS_MONITOR_DATABASE_URL    revenueos_monitor      (ONLY the monitor process, and never with another URL)
#   REVENUEOS_AGENT_DATABASE_URL      revenueos_agent        (ONLY the agent worker, and never with another URL)
# `--db` selects the VALUE (which database: dev -> REVENUEOS_DB, test -> REVENUEOS_TEST_DB); `--stack`
# selects the port. `--dsns` (comma list of app,migration,inspector,relay,purge,monitor,agent,s02-operator,s03-operator,
# s04-operator; default none) selects WHICH URLs
# the command receives, so each command gets only the credentials it needs: the API never sees the
# migration or inspector URL, the QA suite never sees the migration URL, and so on.
#
# `--dsns s02-operator` gives NO URL: it exports what infra/local/s02-operator.sh needs, the two passwords
# REVENUEOS_RELAY_PASSWORD and REVENUEOS_PURGE_PASSWORD and the database name REVENUEOS_OPERATOR_DB.
# The two passwords come from the env file. If the env file has neither, the LOCAL stack refuses; the
# disposable GATE stack uses generated ones, kept in infra/local/.state/gate-s02-roles.env (mode 600).
#
# `--dsns s03-operator` gives NO URL either: it exports what infra/local/s03-operator.sh needs, the password
# REVENUEOS_MONITOR_PASSWORD and the database name REVENUEOS_OPERATOR_DB. A missing password is treated the
# same way; the GATE stack keeps its generated one in infra/local/.state/gate-s03-roles.env (mode 600).
#
# `--dsns s04-operator`: the same for infra/local/s04-operator.sh, with REVENUEOS_AGENT_PASSWORD and
# infra/local/.state/gate-s04-roles.env.
#
# Always exported (not secrets): REVENUEOS_ENV (= --profile), COMPOSE_PROJECT_NAME, REVENUEOS_STACK,
# REVENUEOS_PG_HOST_PORT, REVENUEOS_COMPOSE_FILE, REVENUEOS_COMPOSE_ENV_FILE, REVENUEOS_OWNER_USER,
# REVENUEOS_APP_USER, REVENUEOS_DB, REVENUEOS_TEST_DB, REVENUEOS_MIGRATION_DB_ROLE (the migration
# role NAME, which the API's startup check compares against; Q-65 (ADR-Q6) / §8.2).
# `--dsns inspector` also exports REVENUEOS_INSPECTOR_PASSWORD (needed by the Q-61 (ADR-Q2) fixture).
#
# Why a wrapper instead of `set -a; . infra/local/.env`:
#   * Allowlist, not source. The env file is PARSED (never executed) and only the keys below are
#     read. POSTGRES_SUPERUSER / POSTGRES_SUPERUSER_PASSWORD are never exported to any command;
#     only `docker compose` reads them, from --env-file (A-13, S01-SEC-23). Every inherited
#     *DATABASE_URL / password variable is unset first, so a stale URL from the caller's shell can
#     never leak into a run.
#   * URLs are DERIVED (user, password, 127.0.0.1, port, database), so one .env serves the dev
#     stack (port 55432) and the dedicated gate stack (port 25433).
#   * Loopback only; identifier and password charsets checked; REVENUEOS_ENV in the file must be
#     `local`. Anything else fails closed with exit 2 and a one-line reason (never a secret value).
#
# Stacks:  local = project revenueos-local, docker-compose.yml, host port POSTGRES_HOST_PORT,
#                  named volume revenueos_local_pgdata.
#          gate  = project revenueos-gate, + docker-compose.gate.yml (tmpfs data, connection
#                  logging H-SEC-10), host port REVENUEOS_GATE_PG_PORT (default 25433).
#
# Two copies of the repository on one machine have the same project name, so `make up` or `make down` in the second copy
# would replace or remove the containers of the first. `compose` therefore refuses on the LOCAL stack, before it changes
# anything, if a container of the project was started from another folder. Only the subcommands of READS go through
# unchecked. `check-folder` makes the same check and nothing else, for a command that reaches the database without `compose`:
# every target of the Makefile that writes to a database begins with it, and so do the operator steps before a migration and the
# rotation of the passwords (stack-folder.sh).
# To let this folder take the stack over, name the other one, for that one command:
#   REVENUEOS_REPLACE_STACK_OF=/the/other/copy/infra/local make up
set -euo pipefail

die() { echo "run-with-env: $*" >&2; exit 2; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
. infra/local/test-ports.sh

stack=local db=dev profile=local dsns=""
while (($#)); do
  case "$1" in
    --stack) stack="${2:?}"; shift 2 ;;
    --db) db="${2:?}"; shift 2 ;;
    --profile) profile="${2:?}"; shift 2 ;;
    --dsns) dsns="${2?}"; shift 2 ;;
    --) shift; break ;;
    -*) die "unknown option $1" ;;
    *) break ;;
  esac
done
(($#)) || die "no command given"
case "$stack" in local|gate) ;; *) die "--stack must be local or gate" ;; esac
case "$db" in dev|test) ;; *) die "--db must be dev or test" ;; esac
case "$profile" in local|test) ;; *) die "--profile must be local or test (this wrapper never runs production)" ;; esac
want_app=0 want_mig=0 want_insp=0 want_relay=0 want_purge=0 want_s02op=0 want_monitor=0 want_s03op=0 want_agent=0 want_s04op=0
IFS=',' read -r -a _dsn_list <<<"$dsns"
for d in "${_dsn_list[@]}"; do
  case "$d" in
    app) want_app=1 ;; migration) want_mig=1 ;; inspector) want_insp=1 ;;
    relay) want_relay=1 ;; purge) want_purge=1 ;; s02-operator) want_s02op=1 ;;
    monitor) want_monitor=1 ;; s03-operator) want_s03op=1 ;;
    agent) want_agent=1 ;; s04-operator) want_s04op=1 ;; ""|none) ;;
    *) die "--dsns accepts app,migration,inspector,relay,purge,monitor,agent,s02-operator,s03-operator,s04-operator (got '$d')" ;;
  esac
done
others=$((want_app + want_mig + want_insp + want_relay + want_purge + want_s02op + want_s03op + want_s04op))
if ((want_monitor)) && ((others || want_agent)); then
  die "--dsns monitor goes alone: a process that holds the monitor URL holds no other (S03-ratified §2)"
fi
if ((want_agent)) && ((others)); then
  die "--dsns agent goes alone: a process that holds the agent URL holds no other (S04-ratified §2.1)"
fi
if ((want_insp)) && [[ "$db" != test ]]; then
  die "the inspector exists only in the test database: use --db test with --dsns inspector"
fi

BASE_COMPOSE="infra/local/docker-compose.yml"
GATE_COMPOSE="infra/local/docker-compose.gate.yml"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}"
[[ -f "$ENV_FILE" ]] || die "missing $ENV_FILE. Create it once with: cp infra/local/.env.example infra/local/.env"

ALLOWED_KEYS=(REVENUEOS_ENV POSTGRES_HOST_PORT REVENUEOS_GATE_PG_PORT
  REVENUEOS_OWNER_USER REVENUEOS_OWNER_PASSWORD REVENUEOS_APP_USER REVENUEOS_APP_PASSWORD
  REVENUEOS_DB REVENUEOS_TEST_DB REVENUEOS_INSPECTOR_PASSWORD
  REVENUEOS_RELAY_PASSWORD REVENUEOS_PURGE_PASSWORD REVENUEOS_MONITOR_PASSWORD REVENUEOS_AGENT_PASSWORD)
declare -A cfg=()
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
  [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || die "unparseable line in $ENV_FILE (expected KEY=VALUE)"
  key="${BASH_REMATCH[1]}" val="${BASH_REMATCH[2]}"
  for k in "${ALLOWED_KEYS[@]}"; do [[ "$k" == "$key" ]] && cfg[$key]="$val"; done
done < "$ENV_FILE"

need() { [[ -n "${cfg[$1]:-}" ]] || die "$1 is not set in $ENV_FILE (see infra/local/.env.example)"; }
for k in REVENUEOS_ENV POSTGRES_HOST_PORT REVENUEOS_OWNER_USER REVENUEOS_OWNER_PASSWORD \
         REVENUEOS_APP_USER REVENUEOS_APP_PASSWORD REVENUEOS_DB REVENUEOS_TEST_DB; do need "$k"; done
((want_insp)) && need REVENUEOS_INSPECTOR_PASSWORD
# The passwords named in $2... for the disposable GATE stack (tmpfs data), if the env file has none of them:
# generated once into infra/local/.state/$1, then reused by every command of the stack.
gate_passwords() {
  local gen_file="infra/local/.state/$1" gen_tmp key val k found=""; shift
  [[ "$stack" == gate ]] || return 0
  for k in "$@"; do found+="${cfg[$k]:-}"; done
  [[ -z "$found" ]] || return 0
  mkdir -p infra/local/.state && chmod 700 infra/local/.state
  if [[ ! -f "$gen_file" ]]; then
    gen_tmp="$(umask 077; mktemp "infra/local/.state/.${gen_file##*/}.XXXXXX")"
    for k in "$@"; do printf '%s=%s\n' "$k" "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"; done >"$gen_tmp"
    ln "$gen_tmp" "$gen_file" 2>/dev/null || true   # atomic: a parallel run keeps the first file
    rm -f "$gen_tmp"
  fi
  while IFS='=' read -r key val; do
    for k in "$@"; do [[ "$k" != "$key" ]] || cfg[$key]="$val"; done
  done <"$gen_file"
}
if ((want_relay || want_purge || want_s02op)); then
  gate_passwords gate-s02-roles.env REVENUEOS_RELAY_PASSWORD REVENUEOS_PURGE_PASSWORD
  need REVENUEOS_RELAY_PASSWORD; need REVENUEOS_PURGE_PASSWORD
fi
if ((want_monitor || want_s03op)); then
  gate_passwords gate-s03-roles.env REVENUEOS_MONITOR_PASSWORD
  need REVENUEOS_MONITOR_PASSWORD
fi
if ((want_agent || want_s04op)); then
  gate_passwords gate-s04-roles.env REVENUEOS_AGENT_PASSWORD
  need REVENUEOS_AGENT_PASSWORD
fi
[[ "${cfg[REVENUEOS_ENV]}" == local ]] || die "REVENUEOS_ENV in $ENV_FILE must be 'local' (this stack is local-only)"
for k in REVENUEOS_OWNER_USER REVENUEOS_APP_USER REVENUEOS_DB REVENUEOS_TEST_DB; do
  [[ "${cfg[$k]}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || die "$k is not a safe identifier"
done
for k in REVENUEOS_OWNER_PASSWORD REVENUEOS_APP_PASSWORD REVENUEOS_INSPECTOR_PASSWORD \
         REVENUEOS_RELAY_PASSWORD REVENUEOS_PURGE_PASSWORD REVENUEOS_MONITOR_PASSWORD REVENUEOS_AGENT_PASSWORD; do
  [[ -z "${cfg[$k]:-}" || "${cfg[$k]}" =~ ^[A-Za-z0-9._~-]{12,128}$ ]] \
    || die "$k must match ^[A-Za-z0-9._~-]{12,128}\$ (URL-safe local placeholder)"
done
[[ "${cfg[REVENUEOS_OWNER_USER]}" != "${cfg[REVENUEOS_APP_USER]}" ]] \
  || die "REVENUEOS_APP_USER equals REVENUEOS_OWNER_USER: the app role must not be the migration role (§8.2)"
for u in "${cfg[REVENUEOS_OWNER_USER]}" "${cfg[REVENUEOS_APP_USER]}"; do
  case ",${REVENUEOS_FORBIDDEN_DB_USERS:-revenueos_local_superuser,postgres}," in
    *",$u,"*) die "role '$u' is a forbidden DB user (A-13)" ;;
  esac
done

if [[ "$stack" == gate ]]; then
  port="${cfg[REVENUEOS_GATE_PG_PORT]:-$GATE_PG_PORT}"
  [[ "$port" != "$OLD_GATE_PG_PORT" ]] || port="$GATE_PG_PORT"   # an .env from before SR-131
  project=revenueos-gate
  compose_files=(-f "$BASE_COMPOSE" -f "$GATE_COMPOSE")
  export REVENUEOS_GATE_PG_PORT="$port"
else
  port="${cfg[POSTGRES_HOST_PORT]}"
  project=revenueos-local
  compose_files=(-f "$BASE_COMPOSE")
fi
[[ "$port" =~ ^[0-9]{4,5}$ ]] || die "database host port must be numeric"
if [[ "$stack" == gate && "$port" == "${cfg[POSTGRES_HOST_PORT]}" ]]; then
  die "gate port equals the dev port ${cfg[POSTGRES_HOST_PORT]}; set REVENUEOS_GATE_PG_PORT to a free port"
fi

# Clean slate: nothing URL-like, password-like or superuser-like survives from the caller.
while IFS= read -r var; do unset "$var"; done < <(compgen -e \
  | grep -E '(DATABASE_URL$|^POSTGRES_SUPERUSER|^PGPASSWORD$|^PGUSER$|^PGHOST$|^REVENUEOS_[A-Z_]*PASSWORD$|^REVENUEOS_MIGRATION_DB_ROLE$|^REVENUEOS_OPERATOR_DB$)' || true)

target_db="${cfg[REVENUEOS_DB]}"; [[ "$db" == test ]] && target_db="${cfg[REVENUEOS_TEST_DB]}"
url() { printf 'postgresql://%s:%s@127.0.0.1:%s/%s' "$1" "$2" "$port" "$3"; }

export REVENUEOS_ENV="$profile"
export COMPOSE_PROJECT_NAME="$project"
export REVENUEOS_STACK="$stack"
export REVENUEOS_PG_HOST_PORT="$port"
export REVENUEOS_COMPOSE_FILE="$BASE_COMPOSE"          # read by tests/fixtures/create_inspector_role.sh
export REVENUEOS_COMPOSE_ENV_FILE="$ENV_FILE"
export REVENUEOS_OWNER_USER="${cfg[REVENUEOS_OWNER_USER]}" REVENUEOS_APP_USER="${cfg[REVENUEOS_APP_USER]}"
export REVENUEOS_DB="${cfg[REVENUEOS_DB]}" REVENUEOS_TEST_DB="${cfg[REVENUEOS_TEST_DB]}"
export REVENUEOS_MIGRATION_DB_ROLE="${cfg[REVENUEOS_OWNER_USER]}"
if ((want_app)); then
  REVENUEOS_APP_DATABASE_URL="$(url "${cfg[REVENUEOS_APP_USER]}" "${cfg[REVENUEOS_APP_PASSWORD]}" "$target_db")"
  export REVENUEOS_APP_DATABASE_URL
fi
if ((want_mig)); then
  REVENUEOS_MIGRATION_DATABASE_URL="$(url "${cfg[REVENUEOS_OWNER_USER]}" "${cfg[REVENUEOS_OWNER_PASSWORD]}" "$target_db")"
  export REVENUEOS_MIGRATION_DATABASE_URL
fi
if ((want_insp)); then
  export REVENUEOS_INSPECTOR_PASSWORD="${cfg[REVENUEOS_INSPECTOR_PASSWORD]}"
  REVENUEOS_INSPECTOR_DATABASE_URL="$(url revenueos_qa_inspector "$REVENUEOS_INSPECTOR_PASSWORD" "$target_db")"
  export REVENUEOS_INSPECTOR_DATABASE_URL
fi

if ((want_relay)); then
  REVENUEOS_RELAY_DATABASE_URL="$(url revenueos_relay "${cfg[REVENUEOS_RELAY_PASSWORD]}" "$target_db")"
  export REVENUEOS_RELAY_DATABASE_URL
fi
if ((want_purge)); then
  REVENUEOS_PURGE_DATABASE_URL="$(url revenueos_purge "${cfg[REVENUEOS_PURGE_PASSWORD]}" "$target_db")"
  export REVENUEOS_PURGE_DATABASE_URL
fi
if ((want_s02op)); then
  export REVENUEOS_RELAY_PASSWORD="${cfg[REVENUEOS_RELAY_PASSWORD]}" REVENUEOS_PURGE_PASSWORD="${cfg[REVENUEOS_PURGE_PASSWORD]}"
  export REVENUEOS_OPERATOR_DB="$target_db"
fi
if ((want_monitor)); then
  REVENUEOS_MONITOR_DATABASE_URL="$(url revenueos_monitor "${cfg[REVENUEOS_MONITOR_PASSWORD]}" "$target_db")"
  export REVENUEOS_MONITOR_DATABASE_URL
fi
if ((want_s03op)); then
  export REVENUEOS_MONITOR_PASSWORD="${cfg[REVENUEOS_MONITOR_PASSWORD]}" REVENUEOS_OPERATOR_DB="$target_db"
fi
if ((want_agent)); then
  REVENUEOS_AGENT_DATABASE_URL="$(url revenueos_agent "${cfg[REVENUEOS_AGENT_PASSWORD]}" "$target_db")"
  export REVENUEOS_AGENT_DATABASE_URL
fi
if ((want_s04op)); then
  export REVENUEOS_AGENT_PASSWORD="${cfg[REVENUEOS_AGENT_PASSWORD]}" REVENUEOS_OPERATOR_DB="$target_db"
fi

# Subcommands of docker compose that neither create, change nor remove a container. Anything else is checked, also one that is
# new or that this loop does not recognise.
READS=" config events exec images logs ls port ps stats top version "
only_reads() { # $@ = the arguments of docker compose
  local sub=""
  while (($#)); do
    case "$1" in --profile) shift; (($#)) || break ;; --profile=*) ;; *) sub="$1"; break ;; esac
    shift
  done
  [[ -n "$sub" && "$READS" == *" $sub "* ]]
}
. infra/local/stack-folder.sh

if [[ "$1" == check-folder ]]; then
  (($# == 1)) || die "check-folder takes no arguments"
  [[ "$stack" != local ]] || refuse_the_stack_of_another_folder run-with-env "$project" "$ROOT/infra/local"
  exit 0
fi
if [[ "$1" == compose ]]; then
  shift
  command -v docker >/dev/null || die "docker not found (prerequisite: Docker Engine + Compose v2)"
  [[ "$stack" != local ]] || only_reads "$@" || refuse_the_stack_of_another_folder run-with-env "$project" "$ROOT/infra/local"
  exec docker compose "${compose_files[@]}" --env-file "$ENV_FILE" "$@"
fi
exec "$@"
