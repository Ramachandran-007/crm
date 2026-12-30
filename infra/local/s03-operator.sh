#!/usr/bin/env bash
# Revenue OS — operator steps for the S03 role revenueos_monitor (D-53, S03-ratified §2). LOCAL and TEST only.
#
#   infra/local/s03-operator.sh before-migration   create the role revenueos_monitor
#   infra/local/s03-operator.sh after-migration    compare the whole role catalog with the database; changes nothing
#
# The owner's own database (stack `local`): before-migration refuses there, because docs/decisions/S03-ratified.md §2
# is a proposal until the owner has approved the pull request that carries it. After that the owner, and nobody else,
# sets REVENUEOS_S03_MONITOR_APPROVED=yes for this one command. No target, script or test sets it. "The owner's
# database" means the project name revenueos-local OR a container that uses the data volume revenueos_local_pgdata,
# whatever the project is called. Throwaway test stacks may run the step at any time.
#
# Order: s02-operator.sh, s03-operator.sh and s04-operator.sh before-migration, migrate, then the same three
#        after-migration. From migration 0005 on, the migration command refuses without the S04 role, and
#        after-migration here compares that role too.
#
# before-migration: psql as the superuser over the container's Unix socket (Q-61 (ADR-Q2) operator path). The role
#   gets LOGIN and no other attribute, at most 2 connections, and no privilege on any table (migration 0004 gives
#   those). If the role exists and differs in any way (attribute, setting, connection limit, membership in either
#   direction, ownership, a privilege it must not have), the step refuses, names the difference and changes
#   nothing: remove it by hand, or drop the role, then repeat. If it is as it must be, only its password is set
#   again. Only a SCRAM verifier is sent, never the password.
#   In both databases it also takes EXECUTE on lo_create, lo_creat and lo_from_bytea away from PUBLIC (SR-126): with
#   it every login role could write large objects, which no grant and no row security of ours covers. The migration
#   to 0004 needs this step, and the downgrade to 0003 does not undo it: S02 uses no large objects.
# after-migration: reads the live catalog over the same socket and compares it with
#   packages/persistence/src/revenueos_persistence/role_catalog.py. No connection string is used, so no
#   process here holds the monitor string.
#
# Env: REVENUEOS_MONITOR_PASSWORD (before-migration only), REVENUEOS_DB, REVENUEOS_TEST_DB, REVENUEOS_OPERATOR_DB
#      (after-migration only), COMPOSE_PROJECT_NAME, REVENUEOS_COMPOSE_FILE, REVENUEOS_COMPOSE_ENV_FILE.
#      run-with-env.sh --dsns s03-operator sets them all.
# Exit: 0 done; 1 a step failed or the catalog differs; 2 refused before connecting.
set -euo pipefail

ME=s03-operator
refuse() { echo "$ME: refused: $*" >&2; exit 2; }
fail() { echo "$ME: FAILED: $*" >&2; exit 1; }
usage() {
  cat <<'HELP'
usage: s03-operator.sh before-migration | after-migration
  before-migration  create the role revenueos_monitor (read only; no table privilege yet), or refuse if it differs
  after-migration   compare every role, privilege and policy with the reviewed catalog; changes nothing
Do NOT run before-migration on the owner's own database (stack `local`) before the owner has approved the pull
request that carries docs/decisions/S03-ratified.md section 2: the step refuses there without the owner's
REVENUEOS_S03_MONITOR_APPROVED=yes. Throwaway test stacks may run it at any time.
HELP
}
approved() { [[ "${REVENUEOS_S03_MONITOR_APPROVED:-}" == yes ]]; }
refuse_unapproved() {
  cat >&2 <<EOF
$ME: refused: $1.
  This step creates the role revenueos_monitor, which can read IDs, states and times of all tenants. The owner has
  not said yet that the S03 pull request is approved, and the role may exist here only after that. Nothing was changed.
  Owner, after you have approved the S03 pull request, run:
    REVENUEOS_S03_MONITOR_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s03-operator infra/local/s03-operator.sh before-migration
  and then: make migrate
EOF
  exit 2
}

case "${1:-}" in -h|--help|help) usage; exit 0 ;; esac
(($# == 1)) || { usage >&2; refuse "exactly one step is needed"; }
STEP="$1"
case "$STEP" in before-migration|after-migration) ;; *) usage >&2; refuse "unknown step '$STEP'" ;; esac
case "${REVENUEOS_ENV:-production}" in
  local|test) ;;
  *) refuse "REVENUEOS_ENV='${REVENUEOS_ENV:-}' (local and test only; unset means production)" ;;
esac
[[ -n "${COMPOSE_PROJECT_NAME:-}" ]] || refuse "COMPOSE_PROJECT_NAME is not set: name the stack (run-with-env.sh does)"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${REVENUEOS_COMPOSE_FILE:-$ROOT/infra/local/docker-compose.yml}"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-$ROOT/infra/local/.env}"

# One psql session in the container, as in s02-operator.sh. $1 = database; then names of variables to pass in,
# `--`, and psql arguments; SQL on stdin.
psql_socket() {
  local db="$1"; shift
  local env_args=() psql_args=()
  while (($#)) && [[ "$1" != -- ]]; do env_args+=(-e "$1"); shift; done
  (($#)) && shift
  psql_args=("$@")
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T "${env_args[@]}" postgres bash -c '
    set -euo pipefail
    [[ -z "${PGHOST:-}" ]] || { echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; }
    db="$1"; shift
    exec psql -X -q -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:?}" --dbname "$db" "$@"' _ "$db" "${psql_args[@]}"
}

# Which container would answer, and is it the owner's? The project name alone does not say it: the compose file without
# the gate override uses the same data volume under every project name.
check_whose_database() {
  local container facts
  container="$(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps -q postgres)" \
    || fail "before-migration: docker compose does not answer; nothing was changed"
  [[ "$container" =~ ^[0-9a-f]+$ ]] || fail "before-migration: no single running postgres container in project $COMPOSE_PROJECT_NAME; nothing was changed"
  facts="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}{{range .Mounts}} {{.Name}}{{end}}' "$container")" \
    || fail "before-migration: the container cannot be inspected; nothing was changed"
  if [[ " $facts " == *" revenueos-local "* || " $facts " == *" revenueos_local_pgdata "* ]] && ! approved; then
    refuse_unapproved "this container holds the owner's own database"
  fi
}

# The SCRAM-SHA-256 verifier of the password in variable $1, computed by the rotation script's own function.
scram_verifier() {
  local verifier
  verifier="$(python3 -I -B -c 'import os, sys
sys.path.insert(0, sys.argv[1])
from rotate_local_passwords import scram_verifier
print(scram_verifier(os.environ[sys.argv[2]]))' "$ROOT/infra/local" "$1")" || return 1
  # Anything else would be taken by the server as a plaintext password.
  [[ "$verifier" =~ ^SCRAM-SHA-256\$[0-9]+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$ ]] || return 1
  printf '%s' "$verifier"
}

before_migration() {
  local db
  [[ "$COMPOSE_PROJECT_NAME" != revenueos-local ]] || approved || refuse_unapproved "revenueos-local is the owner's own database"
  [[ -n "${REVENUEOS_MONITOR_PASSWORD:-}" ]] \
    || refuse "REVENUEOS_MONITOR_PASSWORD is not set. The owner adds it to infra/local/.env (make rotate-local-passwords does), then repeat"
  [[ "$REVENUEOS_MONITOR_PASSWORD" =~ ^[A-Za-z0-9._-]{12,128}$ ]] \
    || refuse "REVENUEOS_MONITOR_PASSWORD must match ^[A-Za-z0-9._-]{12,128}\$"
  for db in "${REVENUEOS_DB:-}" "${REVENUEOS_TEST_DB:-}"; do
    [[ "$db" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || refuse "REVENUEOS_DB and REVENUEOS_TEST_DB must be set to safe names"
  done
  # The local stack of another copy of this repository is left alone, by the same check as in run-with-env.sh (SR-150).
  if [[ "$COMPOSE_PROJECT_NAME" == revenueos-local ]]; then
    . "$ROOT/infra/local/stack-folder.sh"
    refuse_the_stack_of_another_folder "$ME" "$COMPOSE_PROJECT_NAME" "$ROOT/infra/local"
  fi
  check_whose_database
  local S03_MONITOR_VERIFIER
  S03_MONITOR_VERIFIER="$(scram_verifier REVENUEOS_MONITOR_PASSWORD)" || refuse "cannot compute the monitor verifier"
  export S03_MONITOR_VERIFIER

  # First only look, in both databases: a refusal must leave everything as it was.
  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "before-migration in database $db: nothing was changed"
BEGIN TRANSACTION READ ONLY;
DO $$ DECLARE found text; BEGIN
  SELECT string_agg(what, '; ' ORDER BY what) INTO found FROM (
    SELECT format('%s on %s', x.privilege_type, c.oid::regclass) AS what
      FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_monitor'
    UNION
    SELECT format('%s (%s) on %s', x.privilege_type, a.attname, a.attrelid::regclass)
      FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_monitor'
       AND (x.privilege_type <> 'SELECT' OR x.is_grantable OR to_regclass('public.goal_operations') IS NULL)
    UNION
    SELECT 'CREATE on schema ' || n.nspname
      FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_monitor' AND x.privilege_type <> 'USAGE') p;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'refused: revenueos_monitor already holds privileges in database % that it must not have now: %',
                    current_database(), found; END IF;
END $$;
COMMIT;
SQL
  done

  psql_socket postgres S03_MONITOR_VERIFIER -- -v db="$REVENUEOS_DB" -v test_db="$REVENUEOS_TEST_DB" <<'SQL' \
    || fail "before-migration: no role was changed"
\getenv monitor_verifier S03_MONITOR_VERIFIER
BEGIN;
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_monitor') AS new \gset
\if :new
CREATE ROLE revenueos_monitor WITH LOGIN
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT CONNECTION LIMIT 2;
ALTER ROLE revenueos_monitor SET default_transaction_read_only = on;
ALTER ROLE revenueos_monitor SET statement_timeout = '15s';
ALTER ROLE revenueos_monitor SET lock_timeout = '5s';
ALTER ROLE revenueos_monitor SET idle_in_transaction_session_timeout = '15s';
\endif
-- A role that was here before must be exactly this one. Nothing is corrected silently: a difference means
-- that somebody changed the role, and a person must look at it.
DO $$ DECLARE r pg_roles; found text; BEGIN
  SELECT * INTO STRICT r FROM pg_roles WHERE rolname = 'revenueos_monitor';
  SELECT string_agg(what, '; ' ORDER BY what) INTO found FROM (
    SELECT unnest(ARRAY[
      CASE WHEN r.rolsuper THEN 'is a superuser' END,
      CASE WHEN r.rolbypassrls THEN 'has bypassrls' END,
      CASE WHEN r.rolcreaterole THEN 'has createrole' END,
      CASE WHEN r.rolcreatedb THEN 'has createdb' END,
      CASE WHEN r.rolreplication THEN 'has replication' END,
      CASE WHEN r.rolinherit THEN 'has inherit' END,
      CASE WHEN NOT r.rolcanlogin THEN 'cannot log in' END,
      CASE WHEN r.rolvaliduntil IS NOT NULL THEN 'has an expiry date' END,
      CASE WHEN r.rolconnlimit <> 2 THEN format('has connection limit %s, not 2', r.rolconnlimit) END])
    UNION ALL
    SELECT CASE WHEN m.member = r.oid THEN format('is a member of %s, granted by %s', m.roleid::regrole, m.grantor::regrole)
                ELSE format('has the member %s, granted by %s', m.member::regrole, m.grantor::regrole) END
      FROM pg_auth_members m WHERE r.oid IN (m.member, m.roleid)
    UNION ALL
    SELECT format('has passed on a membership: %s to %s', m.roleid::regrole, m.member::regrole)
      FROM pg_auth_members m WHERE m.grantor = r.oid AND r.oid NOT IN (m.member, m.roleid)
    UNION ALL
    SELECT 'owns an object' WHERE EXISTS (
      SELECT 1 FROM pg_shdepend d WHERE d.refclassid = 'pg_authid'::regclass AND d.refobjid = r.oid AND d.deptype = 'o')
    UNION ALL
    SELECT 'has settings of its own in one database'
     WHERE EXISTS (SELECT 1 FROM pg_db_role_setting s WHERE s.setrole = r.oid AND s.setdatabase <> 0)
    UNION ALL
    SELECT 'has other settings than the reviewed ones' WHERE NOT EXISTS (
      SELECT 1 FROM pg_db_role_setting s WHERE s.setrole = r.oid AND s.setdatabase = 0
         AND (SELECT array_agg(v ORDER BY v) FROM unnest(s.setconfig) v) = ARRAY['default_transaction_read_only=on',
             'idle_in_transaction_session_timeout=15s', 'lock_timeout=5s', 'statement_timeout=15s'])
  ) p (what) WHERE what IS NOT NULL;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'refused: the role revenueos_monitor exists, but it %', found
      USING HINT = 'Find out who changed it. Then undo it by hand as the superuser, or drop the role, and repeat.'; END IF;
END $$;
ALTER ROLE revenueos_monitor PASSWORD :'monitor_verifier';
REVOKE ALL ON DATABASE :"db", :"test_db", postgres FROM revenueos_monitor;
GRANT CONNECT ON DATABASE :"db", :"test_db" TO revenueos_monitor;
COMMIT;
SQL

  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "before-migration in database $db: the role exists, but this database is not ready; repeat the step"
BEGIN;
GRANT USAGE ON SCHEMA public TO revenueos_monitor;
REVOKE EXECUTE ON FUNCTION pg_catalog.lo_create(oid), pg_catalog.lo_creat(integer),
                           pg_catalog.lo_from_bytea(oid, bytea) FROM PUBLIC;
COMMIT;
SQL
  done
  echo "$ME: before-migration done: revenueos_monitor exists (no table privilege given); next: migrate"
}

after_migration() {
  [[ "${REVENUEOS_OPERATOR_DB:-}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || refuse "REVENUEOS_OPERATOR_DB is not set or not a safe name"
  local python="$ROOT/.venv/bin/python" run sql live
  [[ -x "$python" ]] || refuse "root .venv missing; run 'make bootstrap'"
  run='import sys
from revenueos_persistence.role_catalog import main
sys.exit(main(sys.argv[1:]))'
  sql="$("$python" -I -B -c "$run" sql)" || fail "after-migration: the reviewed catalog could not be read"
  live="$(printf 'BEGIN TRANSACTION READ ONLY;\n%s;\nCOMMIT;\n' "$sql" | psql_socket "$REVENUEOS_OPERATOR_DB" -- -A -t)" \
    || fail "after-migration: the live catalog could not be read; this is NOT a clean result"
  "$python" -I -B -c "$run" compare <<<"$live" \
    || fail "after-migration: database $REVENUEOS_OPERATOR_DB differs from the reviewed catalog (lines above)"
  echo "$ME: after-migration done: roles, privileges and policies of database $REVENUEOS_OPERATOR_DB equal the reviewed catalog"
}

case "$STEP" in
  before-migration) before_migration ;;
  after-migration) after_migration ;;
esac
