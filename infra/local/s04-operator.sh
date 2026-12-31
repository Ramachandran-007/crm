#!/usr/bin/env bash
# Revenue OS — operator steps for the S04 role revenueos_agent (D-61, S04-ratified §2.1) and for the rights to advisory
# locks (SR-153, S04 design §24.1). LOCAL and TEST only.
#
#   infra/local/s04-operator.sh before-migration   create the role revenueos_agent
#   infra/local/s04-operator.sh lock-rights        only the app and the owner role may take advisory locks
#   infra/local/s04-operator.sh after-migration    compare the whole role catalog with the database; changes nothing
#
# The owner's own database (stack `local`): before-migration refuses there, because docs/decisions/S04-ratified.md §2
# is a proposal until the owner has approved the pull request that carries it. After that the owner, and nobody else,
# sets REVENUEOS_S04_AGENT_APPROVED=yes for this one command. No target, script or test sets it. "The owner's
# database" means the project name revenueos-local OR a container that uses the data volume revenueos_local_pgdata,
# whatever the project is called. Throwaway test stacks may run the step at any time.
# lock-rights refuses there in the same way, because docs/architecture/S04_PLANNER_DESIGN.md §24.1 changes rights in the
# database and is a proposal until the owner has approved the pull request that carries it. It has a word of its own,
# REVENUEOS_SR153_RIGHTS_APPROVED=yes: the word for the agent role is not the word for this step.
#
# Order: stop workers and relay; s02-, s03- and s04-operator.sh before-migration; s04-operator.sh lock-rights (on a
#        throwaway stack before-migration does that itself); migrate; s02-, s03- and
#        s04-operator.sh after-migration; start API and relay, then the workers.
#
# before-migration: psql as the superuser over the container's Unix socket (Q-61 (ADR-Q2) operator path). The role
#   gets LOGIN and no other attribute, at most 5 connections, and no privilege on any table (migration 0005 gives
#   those). If the role exists and differs in any way (attribute, setting, connection limit, membership in either
#   direction, ownership, a privilege it must not have), the step refuses, names the difference and changes
#   nothing: remove it by hand, or drop the role, then repeat. If it is as it must be, only its password is set
#   again. Only a SCRAM verifier is sent, never the password.
# lock-rights: over the same socket, in both databases, because PostgreSQL keeps these rights in each one. By default every
#   role may take every advisory lock, and no timeout ends one that a busy session holds. So any program of ours, taken
#   over, could hold a tenant's gate without end: no effect and no suspension of that tenant any more. The step takes the
#   16 functions away from PUBLIC and gives back what the product uses. It never gives pg_signal_backend to a role of
#   ours. It can run again at any time. Then it reads the rights back and fails if one is too many or too few, because
#   without the right to change them PostgreSQL only warns. A right that somebody gave to another role is named, not
#   removed.
#   No migration and no downgrade changes these rights. After a restore or an upgrade of PostgreSQL run after-migration,
#   and this step again if it finds a difference.
# after-migration: reads the live catalog over the same socket and compares it with
#   packages/persistence/src/revenueos_persistence/role_catalog.py, every role included. No connection string is
#   used, so no process here holds the agent string.
#
# Env: REVENUEOS_AGENT_PASSWORD (before-migration only; lock-rights needs no password), REVENUEOS_DB, REVENUEOS_TEST_DB, REVENUEOS_OPERATOR_DB
#      (after-migration only), COMPOSE_PROJECT_NAME, REVENUEOS_COMPOSE_FILE, REVENUEOS_COMPOSE_ENV_FILE.
#      run-with-env.sh --dsns s04-operator sets them all.
# Exit: 0 done; 1 a step failed or the catalog differs; 2 refused before connecting.
set -euo pipefail

ME=s04-operator
refuse() { echo "$ME: refused: $*" >&2; exit 2; }
fail() { echo "$ME: FAILED: $*" >&2; exit 1; }
usage() {
  cat <<'HELP'
usage: s04-operator.sh before-migration | lock-rights | after-migration
  before-migration  create the role revenueos_agent (no table privilege yet), or refuse if it differs
  lock-rights       only the app and the owner role may take advisory locks, in both databases (before-migration does
                    this too, but never on the owner's own database)
  after-migration   compare every role, privilege and policy with the reviewed catalog; changes nothing
Do NOT run before-migration on the owner's own database (stack `local`) before the owner has approved the pull
request that carries docs/decisions/S04-ratified.md section 2: the step refuses there without the owner's
REVENUEOS_S04_AGENT_APPROVED=yes. Throwaway test stacks may run it at any time.
The same holds there for lock-rights, before the owner has approved the pull request that carries
docs/architecture/S04_PLANNER_DESIGN.md section 24.1: it refuses without REVENUEOS_SR153_RIGHTS_APPROVED=yes.
HELP
}
approved() {
  if [[ "$STEP" == lock-rights ]]; then [[ "${REVENUEOS_SR153_RIGHTS_APPROVED:-}" == yes ]]
  else [[ "${REVENUEOS_S04_AGENT_APPROVED:-}" == yes ]]; fi
}
refuse_unapproved() {
  if [[ "$STEP" == lock-rights ]]; then
    cat >&2 <<EOF
$ME: refused: $1.
  This step changes who may take advisory locks: from then on only the roles revenueos_app and revenueos_owner. The owner
  has not said yet that the pull request of SR-153 is approved, and the rights may change here only after that. Nothing was
  changed.
  Owner, after you have approved the pull request of SR-153, run:
    REVENUEOS_SR153_RIGHTS_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s04-operator infra/local/s04-operator.sh lock-rights
EOF
    exit 2
  fi
  cat >&2 <<EOF
$ME: refused: $1.
  This step creates the role revenueos_agent, which can read the text of every goal whose model call is open, of any
  customer, and write the result of that call. The owner has not said yet that the S04 pull request is approved, and
  the role may exist here only after that. Nothing was changed.
  Owner, after you have approved the S04 pull request, run:
    REVENUEOS_S04_AGENT_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s04-operator infra/local/s04-operator.sh before-migration
  and then: make migrate
EOF
  exit 2
}

case "${1:-}" in -h|--help|help) usage; exit 0 ;; esac
(($# == 1)) || { usage >&2; refuse "exactly one step is needed"; }
STEP="$1"
case "$STEP" in before-migration|lock-rights|after-migration) ;; *) usage >&2; refuse "unknown step '$STEP'" ;; esac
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
OWNERS_DATABASE=yes
check_whose_database() {
  local container facts
  container="$(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps -q postgres)" \
    || fail "$STEP: docker compose does not answer; nothing was changed"
  [[ "$container" =~ ^[0-9a-f]+$ ]] || fail "$STEP: no single running postgres container in project $COMPOSE_PROJECT_NAME; nothing was changed"
  facts="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}{{range .Mounts}} {{.Name}}{{end}}' "$container")" \
    || fail "$STEP: the container cannot be inspected; nothing was changed"
  if [[ " $facts " != *" revenueos-local "* && " $facts " != *" revenueos_local_pgdata "* ]]; then
    OWNERS_DATABASE=no
  elif ! approved; then
    refuse_unapproved "this container holds the owner's own database"
  fi
}

# What must hold before a step changes anything: the owner's word if it is needed, two safe names, and our own stack.
may_change_the_databases() {
  local db
  for db in "${REVENUEOS_DB:-}" "${REVENUEOS_TEST_DB:-}"; do
    [[ "$db" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || refuse "REVENUEOS_DB and REVENUEOS_TEST_DB must be set to safe names"
  done
  # The local stack of another copy of this repository is left alone, by the same check as in run-with-env.sh (SR-150).
  if [[ "$COMPOSE_PROJECT_NAME" == revenueos-local ]]; then
    . "$ROOT/infra/local/stack-folder.sh"
    refuse_the_stack_of_another_folder "$ME" "$COMPOSE_PROJECT_NAME" "$ROOT/infra/local"
  fi
  check_whose_database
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
  [[ -n "${REVENUEOS_AGENT_PASSWORD:-}" ]] \
    || refuse "REVENUEOS_AGENT_PASSWORD is not set. The owner adds it to infra/local/.env (make rotate-local-passwords does), then repeat"
  [[ "$REVENUEOS_AGENT_PASSWORD" =~ ^[A-Za-z0-9._-]{12,128}$ ]] \
    || refuse "REVENUEOS_AGENT_PASSWORD must match ^[A-Za-z0-9._-]{12,128}\$"
  may_change_the_databases
  local S04_AGENT_VERIFIER
  S04_AGENT_VERIFIER="$(scram_verifier REVENUEOS_AGENT_PASSWORD)" || refuse "cannot compute the agent verifier"
  export S04_AGENT_VERIFIER

  # First only look, in both databases: a refusal must leave everything as it was.
  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "before-migration in database $db: nothing was changed"
BEGIN TRANSACTION READ ONLY;
DO $$ DECLARE found text; BEGIN
  SELECT string_agg(what, '; ' ORDER BY what) INTO found FROM (
    SELECT format('%s on %s', x.privilege_type, c.oid::regclass) AS what
      FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_agent'
    UNION
    SELECT format('%s (%s) on %s', x.privilege_type, a.attname, a.attrelid::regclass)
      FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_agent'
       AND (x.is_grantable OR to_regclass('public.agent_runs') IS NULL
            OR x.privilege_type <> 'SELECT' AND (x.privilege_type NOT IN ('INSERT', 'UPDATE')
                                                 OR a.attrelid IS DISTINCT FROM to_regclass('public.model_calls')))
    UNION
    SELECT 'CREATE on schema ' || n.nspname
      FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) x JOIN pg_roles r ON r.oid = x.grantee
     WHERE r.rolname = 'revenueos_agent' AND x.privilege_type <> 'USAGE') p;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'refused: revenueos_agent already holds privileges in database % that it must not have now: %',
                    current_database(), found; END IF;
END $$;
COMMIT;
SQL
  done

  psql_socket postgres S04_AGENT_VERIFIER -- -v db="$REVENUEOS_DB" -v test_db="$REVENUEOS_TEST_DB" <<'SQL' \
    || fail "before-migration: no role was changed"
\getenv agent_verifier S04_AGENT_VERIFIER
BEGIN;
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_agent') AS new \gset
\if :new
CREATE ROLE revenueos_agent WITH LOGIN
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT CONNECTION LIMIT 5;
ALTER ROLE revenueos_agent SET statement_timeout = '15s';
ALTER ROLE revenueos_agent SET lock_timeout = '5s';
ALTER ROLE revenueos_agent SET idle_in_transaction_session_timeout = '15s';
\endif
-- A role that was here before must be exactly this one. Nothing is corrected silently: a difference means
-- that somebody changed the role, and a person must look at it.
DO $$ DECLARE r pg_roles; found text; BEGIN
  SELECT * INTO STRICT r FROM pg_roles WHERE rolname = 'revenueos_agent';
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
      CASE WHEN r.rolconnlimit <> 5 THEN format('has connection limit %s, not 5', r.rolconnlimit) END])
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
         AND (SELECT array_agg(v ORDER BY v) FROM unnest(s.setconfig) v) = ARRAY['idle_in_transaction_session_timeout=15s',
             'lock_timeout=5s', 'statement_timeout=15s'])
  ) p (what) WHERE what IS NOT NULL;
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'refused: the role revenueos_agent exists, but it %', found
      USING HINT = 'Find out who changed it. Then undo it by hand as the superuser, or drop the role, and repeat.'; END IF;
END $$;
ALTER ROLE revenueos_agent PASSWORD :'agent_verifier';
REVOKE ALL ON DATABASE :"db", :"test_db", postgres FROM revenueos_agent;
GRANT CONNECT ON DATABASE :"db", :"test_db" TO revenueos_agent;
COMMIT;
SQL

  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "before-migration in database $db: the role exists, but this database is not ready; repeat the step"
GRANT USAGE ON SCHEMA public TO revenueos_agent;
SQL
  done
  if [[ "$OWNERS_DATABASE" == no ]]; then
    lock_rights
    echo "$ME: before-migration done: revenueos_agent exists (no table privilege given); next: migrate"
  else
    echo "$ME: before-migration done: revenueos_agent exists (no table privilege given); next: lock-rights, then migrate"
  fi
}

lock_rights() {
  local db
  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "lock-rights in database $db: the rights to advisory locks are NOT as they must be there (the line above says why). Put that right and repeat the step"
BEGIN;
DO $$ DECLARE n int; BEGIN
  SELECT count(*) INTO n FROM pg_proc
   WHERE pronamespace = 'pg_catalog'::regnamespace AND proname LIKE '%advisory%' AND proname NOT LIKE '%unlock%';
  IF n <> 16 THEN
    RAISE EXCEPTION 'refused: this PostgreSQL has % functions that take an advisory lock, and 16 were reviewed', n; END IF;
END $$;
SELECT pg_get_userbyid(datdba) AS owner FROM pg_database WHERE datname = current_database() \gset
REVOKE EXECUTE ON FUNCTION
  pg_catalog.pg_advisory_lock(bigint), pg_catalog.pg_advisory_lock(integer, integer),
  pg_catalog.pg_advisory_lock_shared(bigint), pg_catalog.pg_advisory_lock_shared(integer, integer),
  pg_catalog.pg_advisory_xact_lock(bigint), pg_catalog.pg_advisory_xact_lock(integer, integer),
  pg_catalog.pg_advisory_xact_lock_shared(bigint), pg_catalog.pg_advisory_xact_lock_shared(integer, integer),
  pg_catalog.pg_try_advisory_lock(bigint), pg_catalog.pg_try_advisory_lock(integer, integer),
  pg_catalog.pg_try_advisory_lock_shared(bigint), pg_catalog.pg_try_advisory_lock_shared(integer, integer),
  pg_catalog.pg_try_advisory_xact_lock(bigint), pg_catalog.pg_try_advisory_xact_lock(integer, integer),
  pg_catalog.pg_try_advisory_xact_lock_shared(bigint), pg_catalog.pg_try_advisory_xact_lock_shared(integer, integer)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
  pg_catalog.pg_advisory_xact_lock_shared(integer, integer), pg_catalog.pg_advisory_xact_lock(integer, integer)
  TO revenueos_app;
GRANT EXECUTE ON FUNCTION pg_catalog.pg_advisory_xact_lock(integer, integer) TO :"owner";
COMMIT;
-- Read them back. Without the right to change them PostgreSQL only warns, and psql ends with 0. After the commit, so that a
-- right too many for one role does not leave PUBLIC with all of them.
DO $$ DECLARE found text; BEGIN
  WITH live AS (
    SELECT coalesce(g.rolname::text, 'PUBLIC') AS who,
           p.oid::regprocedure::text || CASE WHEN x.is_grantable THEN ' with grant option' ELSE '' END AS what
      FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) x
           LEFT JOIN pg_roles g ON g.oid = x.grantee
     WHERE p.pronamespace = 'pg_catalog'::regnamespace AND x.grantee <> p.proowner
       AND p.proname LIKE '%advisory%' AND p.proname NOT LIKE '%unlock%'
  ), wanted (who, what) AS (
    SELECT pg_get_userbyid(datdba)::text, 'pg_advisory_xact_lock(integer,integer)' FROM pg_database WHERE datname = current_database()
    UNION ALL VALUES ('revenueos_app', 'pg_advisory_xact_lock(integer,integer)'),
                     ('revenueos_app', 'pg_advisory_xact_lock_shared(integer,integer)')
  )
  SELECT string_agg(line, '; ' ORDER BY line) INTO found FROM (
    SELECT format('%s may still execute %s', who, what) FROM (TABLE live EXCEPT TABLE wanted) a
    UNION ALL SELECT format('%s may not execute %s', who, what) FROM (TABLE wanted EXCEPT TABLE live) b) c (line);
  IF found IS NOT NULL THEN
    RAISE EXCEPTION 'the rights to advisory locks in database % are wrong: %', current_database(), found
      USING HINT = 'Only a superuser can change them. A right that a role has too much: find out who gave it, and take it away by hand.'; END IF;
END $$;
SQL
  done
}

lock_rights_step() {
  [[ "$COMPOSE_PROJECT_NAME" != revenueos-local ]] || approved || refuse_unapproved "revenueos-local is the owner's own database"
  may_change_the_databases
  lock_rights
  echo "$ME: lock-rights done: in databases $REVENUEOS_DB and $REVENUEOS_TEST_DB only the app and the owner role may take advisory locks"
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
  lock-rights) lock_rights_step ;;
  after-migration) after_migration ;;
esac
