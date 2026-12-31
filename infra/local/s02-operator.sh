#!/usr/bin/env bash
# Revenue OS: the S02 operator steps for the relay and purge roles. LOCAL AND TEST ONLY.
# Design: docs/architecture/S02_DB_RELAY_DESIGN.md sections 1.5 and 3.8 (D-26, D-27, D-37, SR-77, SR-85).
#
#   infra/local/run-with-env.sh [--stack local|gate] [--db dev|test] --dsns s02-operator -- \
#     infra/local/s02-operator.sh before-migration | after-migration | check-events
#
#   before-migration  Step A, before migration 0003, on the whole cluster. Creates or corrects
#                     revenueos_relay and revenueos_purge: attributes, limits, time-outs, passwords, no
#                     membership in either direction, CONNECT and USAGE on both databases. Grants NOTHING on
#                     any table. Fails, with the statements to run by hand, if one of the two roles passed a
#                     membership on to another role.
#                     Fails if the purge role holds DELETE while its two policies are not there.
#   after-migration   Step B, after 0003 and again after every downgrade and new upgrade, on one database
#                     (--db). Gives the purge role DELETE on goal_requests. Refuses unless both purge
#                     policies exist with the reviewed role, command, kind and text, and unless the role has
#                     no special attribute, owns nothing, is a member of nothing and has no members; checks and
#                     grant run in one transaction.
#   check-events      Read only, on one database (--db). Lists, for every tenant, each quarantined event,
#                     each event waiting longer than REVENUEOS_HELD_EVENT_LIMIT_SECONDS (default 3600, at
#                     least 2880 = 8 attempts x (60 s lease + 300 s backoff)) and each published event
#                     without its inbox row. Run it before gate evidence is taken.
#
# All steps are safe to repeat. Like tests/fixtures/create_inspector_role.sh they run psql INSIDE the
# postgres container as the bootstrap superuser over the Unix socket, never over TCP, outside the test and
# application processes. Record the time window for `make audit-superuser` (SR-12). Passwords travel in the
# environment only and are never printed; the server gets SCRAM verifiers, never a password (SR-95).
#
# Env: REVENUEOS_RELAY_PASSWORD, REVENUEOS_PURGE_PASSWORD (step A only), REVENUEOS_OPERATOR_DB (steps B and
#      check-events), COMPOSE_PROJECT_NAME, REVENUEOS_COMPOSE_FILE, REVENUEOS_COMPOSE_ENV_FILE. run-with-env.sh
#      --dsns s02-operator sets them all.
# Exit: 0 done / no finding; 1 a step failed (nothing granted); 2 refused before connecting;
#       3 check-events found something.
set -euo pipefail

ME=s02-operator
refuse() { echo "$ME: refused: $*" >&2; exit 2; }
fail() { echo "$ME: FAILED: $*" >&2; exit 1; }

STEP="${1:-}"
(($# == 1)) || refuse "usage: s02-operator.sh before-migration | after-migration | check-events"
case "$STEP" in before-migration|after-migration|check-events) ;; *) refuse "unknown step '$STEP'" ;; esac
case "${REVENUEOS_ENV:-production}" in
  local|test) ;;
  *) refuse "REVENUEOS_ENV='${REVENUEOS_ENV:-}' (local and test only; unset means production)" ;;
esac
[[ -n "${COMPOSE_PROJECT_NAME:-}" ]] || refuse "COMPOSE_PROJECT_NAME is not set: name the stack (run-with-env.sh does)"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${REVENUEOS_COMPOSE_FILE:-$ROOT/infra/local/docker-compose.yml}"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-$ROOT/infra/local/.env}"

# One psql session in the container. $1 = database variable name inside the container; SQL on stdin.
# Any further arguments are `-e NAME` / psql `-v name=value` pairs, split at `--`.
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

need_operator_db() {
  [[ "${REVENUEOS_OPERATOR_DB:-}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || refuse "REVENUEOS_OPERATOR_DB is not set or not a safe name"
}

# The local stack of another copy of this repository is left alone, by the same check as in run-with-env.sh (SR-150). Both steps that
# change something ask first; check-events only reads.
own_stack_only() {
  [[ "$COMPOSE_PROJECT_NAME" == revenueos-local ]] || return 0
  . "$ROOT/infra/local/stack-folder.sh"
  refuse_the_stack_of_another_folder "$ME" "$COMPOSE_PROJECT_NAME" "$ROOT/infra/local"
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

# ---- step A ---------------------------------------------------------------------------------------
before_migration() {
  local key db
  for key in REVENUEOS_RELAY_PASSWORD REVENUEOS_PURGE_PASSWORD; do
    [[ -n "${!key:-}" ]] || refuse "$key is not set. Add it to infra/local/.env (make rotate-local-passwords does), then repeat"
    [[ "${!key}" =~ ^[A-Za-z0-9._-]{12,128}$ ]] || refuse "$key must match ^[A-Za-z0-9._-]{12,128}\$"
  done
  [[ "$REVENUEOS_RELAY_PASSWORD" != "$REVENUEOS_PURGE_PASSWORD" ]] || refuse "the two passwords must differ"
  for db in "${REVENUEOS_DB:-}" "${REVENUEOS_TEST_DB:-}"; do
    [[ "$db" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || refuse "REVENUEOS_DB and REVENUEOS_TEST_DB must be set to safe names"
  done

  own_stack_only
  # Only SCRAM verifiers are sent (SR-95): a failing statement would be written to the server log.
  local S02_RELAY_VERIFIER S02_PURGE_VERIFIER
  S02_RELAY_VERIFIER="$(scram_verifier REVENUEOS_RELAY_PASSWORD)" || refuse "cannot compute the relay verifier"
  S02_PURGE_VERIFIER="$(scram_verifier REVENUEOS_PURGE_PASSWORD)" || refuse "cannot compute the purge verifier"
  export S02_RELAY_VERIFIER S02_PURGE_VERIFIER

  psql_socket postgres S02_RELAY_VERIFIER S02_PURGE_VERIFIER -- \
    -v db="$REVENUEOS_DB" -v test_db="$REVENUEOS_TEST_DB" <<'SQL' || fail "step A: no role was changed"
\getenv relay_verifier S02_RELAY_VERIFIER
\getenv purge_verifier S02_PURGE_VERIFIER
BEGIN;
SELECT format('CREATE ROLE %I', n) FROM unnest(ARRAY['revenueos_relay', 'revenueos_purge']) n
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = n) \gexec
ALTER ROLE revenueos_relay WITH LOGIN PASSWORD :'relay_verifier'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT CONNECTION LIMIT 5;
ALTER ROLE revenueos_purge WITH LOGIN PASSWORD :'purge_verifier'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT CONNECTION LIMIT 1;
ALTER ROLE revenueos_relay RESET ALL;
ALTER ROLE revenueos_relay SET statement_timeout = '15s';
ALTER ROLE revenueos_relay SET lock_timeout = '5s';
ALTER ROLE revenueos_relay SET idle_in_transaction_session_timeout = '15s';
ALTER ROLE revenueos_purge RESET ALL;
ALTER ROLE revenueos_purge SET statement_timeout = '60s';
ALTER ROLE revenueos_purge SET lock_timeout = '5s';
ALTER ROLE revenueos_purge SET idle_in_transaction_session_timeout = '15s';
-- What a third role holds is not step A's to remove: name it, deepest grant first.
DO $$ DECLARE ours oid[] := '{revenueos_relay,revenueos_purge}'::regrole[]::oid[]; by_hand text; BEGIN
  WITH RECURSIVE passed_on (roleid, member, grantor, depth) AS (
    SELECT roleid, member, grantor, 1 FROM pg_auth_members WHERE grantor = ANY (ours) AND roleid <> ALL (ours)
    UNION
    SELECT a.roleid, a.member, a.grantor, p.depth + 1
      FROM pg_auth_members a JOIN passed_on p ON a.roleid = p.roleid AND a.grantor = p.member
  ), grants AS (SELECT roleid, member, grantor, max(depth) AS depth FROM passed_on GROUP BY 1, 2, 3)
  SELECT string_agg(format('REVOKE %s FROM %s GRANTED BY %s;', roleid::regrole, member::regrole, grantor::regrole),
                    E'\n  ' ORDER BY depth DESC)
    INTO by_hand FROM grants HAVING bool_or(member <> ALL (ours));
  IF by_hand IS NOT NULL THEN
    RAISE EXCEPTION E'step A refused: revenueos_relay or revenueos_purge has passed a membership on to another role. '
      'Step A does not remove a membership that another role holds. Remove it by hand: run these statements in this '
      'order as the database superuser (psql in the postgres container), then repeat step A. If the other role still '
      'needs the membership, grant it again afterwards as the superuser.\n  %', by_hand;
  END IF;
END $$;
-- Members of nothing, and nobody is a member of them. Without GRANTED BY, a membership that another
-- role gave would stay, with only a warning. CASCADE reaches only grants that this list names too (see
-- above); the statement for a grant that is already gone would warn, so warnings are off here.
SET LOCAL client_min_messages = error;
SELECT format('REVOKE %I FROM %I GRANTED BY %I CASCADE', g.rolname, m.rolname, b.rolname)
  FROM pg_auth_members a JOIN pg_roles g ON g.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
  JOIN pg_roles b ON b.oid = a.grantor
 WHERE m.rolname IN ('revenueos_relay', 'revenueos_purge') OR g.rolname IN ('revenueos_relay', 'revenueos_purge') \gexec
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_auth_members WHERE member IN ('revenueos_relay'::regrole, 'revenueos_purge'::regrole)
                                              OR roleid IN ('revenueos_relay'::regrole, 'revenueos_purge'::regrole))
  THEN RAISE EXCEPTION 'step A refused: a membership of revenueos_relay or revenueos_purge is still there'; END IF;
END $$;
REVOKE ALL ON DATABASE :"db", :"test_db", postgres FROM revenueos_relay, revenueos_purge;
GRANT CONNECT ON DATABASE :"db", :"test_db" TO revenueos_relay, revenueos_purge;
COMMIT;
SQL

  for db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
    psql_socket "$db" <<'SQL' || fail "step A in database $db: nothing was given there"
BEGIN;
-- SR-77: a purge role with DELETE but without its two policies could delete live keys.
DO $$ BEGIN
  IF to_regclass('public.goal_requests') IS NOT NULL
     AND has_table_privilege('revenueos_purge', 'public.goal_requests', 'DELETE')
     AND (SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = 'goal_requests'
           AND roles = '{revenueos_purge}' AND cmd = 'DELETE' AND qual = '(expires_at <= now())'
           AND (policyname, permissive) IN (('goal_requests_purge', 'PERMISSIVE'),
                                            ('goal_requests_purge_limit', 'RESTRICTIVE'))) <> 2
  THEN RAISE EXCEPTION 'step A refused: the purge role holds DELETE without its two policies in database %',
                       current_database(); END IF;
END $$;
REVOKE ALL ON SCHEMA public FROM revenueos_relay, revenueos_purge;
GRANT USAGE ON SCHEMA public TO revenueos_relay, revenueos_purge;
COMMIT;
SQL
  done
  echo "$ME: step A done: revenueos_relay and revenueos_purge exist (no table privilege given); next: migrate"
}

# ---- step B ---------------------------------------------------------------------------------------
after_migration() {
  need_operator_db
  own_stack_only
  psql_socket "$REVENUEOS_OPERATOR_DB" <<'SQL' || fail "step B: nothing was given"
DO $$ BEGIN
  IF to_regclass('public.goal_requests') IS NULL
  THEN RAISE EXCEPTION 'step B refused: database % is not migrated', current_database(); END IF;
END $$;
BEGIN;
LOCK TABLE public.goal_requests IN ACCESS SHARE MODE;  -- the policies cannot change until COMMIT
DO $$ BEGIN
  IF (SELECT count(*) FROM pg_policies
       WHERE schemaname = 'public' AND tablename = 'goal_requests' AND roles = '{revenueos_purge}' AND cmd = 'DELETE'
         AND qual = '(expires_at <= now())' AND with_check IS NULL
         AND (policyname, permissive) IN (('goal_requests_purge', 'PERMISSIVE'),
                                          ('goal_requests_purge_limit', 'RESTRICTIVE'))) <> 2
  THEN RAISE EXCEPTION 'step B refused: the two purge policies are missing or differ'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles r WHERE r.rolname = 'revenueos_purge' AND NOT r.rolsuper AND NOT r.rolbypassrls
                    AND NOT r.rolreplication AND NOT r.rolcreaterole AND NOT r.rolcreatedb
                    AND NOT EXISTS (SELECT 1 FROM pg_auth_members a WHERE r.oid IN (a.member, a.roleid))
                    AND NOT EXISTS (SELECT 1 FROM pg_shdepend d WHERE d.refclassid = 'pg_authid'::regclass
                                       AND d.refobjid = r.oid AND d.deptype = 'o'))
  THEN RAISE EXCEPTION 'step B refused: revenueos_purge is missing, a superuser, BYPASSRLS, REPLICATION, CREATEROLE '
                       'or CREATEDB, is a member of a role, has a member, or owns something'; END IF;
END $$;
GRANT DELETE ON public.goal_requests TO revenueos_purge;
COMMIT;
SQL
  echo "$ME: step B done: revenueos_purge may delete expired goal_requests rows in database $REVENUEOS_OPERATOR_DB"
}

# ---- held events ---------------------------------------------------------------------------------
check_events() {
  need_operator_db
  local limit="${REVENUEOS_HELD_EVENT_LIMIT_SECONDS:-3600}" out count
  [[ "$limit" =~ ^[0-9]{1,7}$ ]] && ((10#$limit >= 2880)) \
    || refuse "REVENUEOS_HELD_EVENT_LIMIT_SECONDS must be a whole number of at least 2880"
  out="$( { echo 'BEGIN TRANSACTION READ ONLY;'
            cat "$ROOT/packages/persistence/src/revenueos_persistence/sql/held_events.sql"
            echo '; COMMIT;'; } \
          | psql_socket "$REVENUEOS_OPERATOR_DB" -- -A -t -F ' ' -v "limit_seconds=$((10#$limit))")" \
    || fail "check-events: this is NOT a clean result"
  count=0
  if [[ -n "$out" ]]; then
    count="$(wc -l <<<"$out")"
    while read -r event tenant finding age; do
      echo "HELD EVENT $finding event_id=$event tenant_id=$tenant age_seconds=$age"
    done <<<"$out"
  fi
  echo "$ME: check-events: $count finding(s) in database $REVENUEOS_OPERATOR_DB (limit $((10#$limit)) s, all tenants)"
  ((count == 0)) || exit 3
}

case "$STEP" in
  before-migration) before_migration ;;
  after-migration) after_migration ;;
  check-events) check_events ;;
esac
