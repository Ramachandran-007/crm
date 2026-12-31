#!/usr/bin/env bash
# Revenue OS - put a saved copy of one of your own local databases back (J-12, docs/runbooks/S04_LOCAL_UPGRADE.md, "Going back").
#
#   make put-back COPY=infra/local/.state/before-….dump
#   infra/local/run-with-env.sh --stack local infra/local/put-back.sh infra/local/.state/before-….dump
#
# It never deletes the present database and never changes a row in it. In this order:
#   1 look for every reason to stop: a copy that cannot be read to its end, a copy of something else or of a newer schema, a program
#     that is still connected, too little space
#   2 save the present state, with the function that upgrade-local.sh uses, and read that copy to its end
#   3 load the old copy into a NEW database, <name>_new_<time>
#   4 compare the new database with the copy: every table, row, right and row rule, and the rights on the database itself.
#     Look at the revision, at the row rules of every table, and at the roles
#   5 swap the names, both in one transaction. PostgreSQL refuses that while a program is connected. The database from before is
#     then <name>_old_<time>, and it stays until the owner deletes it
# If something fails before the swap, the present database is as it was, and only the new one of this run is deleted. After Ctrl-C
# the last line says which database is in place.
#
# The superuser runs what is in the copy, before anything is compared. So use only a copy that upgrade-local.sh or this script has
# made on this computer: another file could change more than its database (SR-158).
#
# A copy brings old states back, and the workflows in Temporal do not go back with it. The runbook says what that means.
#
# Everything goes over the socket of the container, as the superuser, as in the operator steps. The log is
# build/put-back/log.txt (mode 600). It can hold a row of a table, so only the lines with an error are shown.
# LOCAL and TEST only. Env: as run-with-env.sh exports it, without any database URL.
# Exit: 0 done; 1 a step failed, and the present database is as it was unless the last line says something else; 2 refused.
set -euo pipefail

ME=put-back
refuse() { echo "$ME: refused, nothing was changed: $*" >&2; exit 2; }
[[ $# -eq 1 && "$1" != -* ]] || { echo "usage: infra/local/run-with-env.sh --stack local infra/local/put-back.sh infra/local/.state/<file of the copy>" >&2; exit 2; }
case "${REVENUEOS_ENV:-production}" in local|test) ;; *) refuse "REVENUEOS_ENV is not local or test (unset means production)" ;; esac
PROJECT="${COMPOSE_PROJECT_NAME:-}"
[[ -n "$PROJECT" ]] || refuse "COMPOSE_PROJECT_NAME is not set: name the stack (run-with-env.sh does)"
[[ "$PROJECT" != revenueos-local || -z "${CI:-}${GITHUB_ACTIONS:-}" ]] || refuse "the owner's own stack, in CI"
for name in "${REVENUEOS_DB:-}" "${REVENUEOS_TEST_DB:-}"; do
  [[ "$name" =~ ^[a-z_][a-z0-9_]{0,40}$ ]] || refuse "REVENUEOS_DB and REVENUEOS_TEST_DB must be set to safe names of at most 41 characters"
done
FILE="$(realpath -e -- "$1" 2>/dev/null)" || refuse "there is no file $1. See which copies there are: ls infra/local/.state"
[[ -f "$FILE" && ! -L "$1" ]] || refuse "$1 is not a plain file"

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
. infra/local/local-databases.sh
. infra/local/stack-folder.sh
COPIES=infra/local/.state
LOG=build/put-back/log.txt
[[ "$(dirname "$FILE")" == "$(realpath -m "$COPIES")" && "$FILE" == *.dump ]] || refuse "the copy must be a .dump file in $COPIES"
[[ "$PROJECT" != revenueos-local ]] || refuse_the_stack_of_another_folder "$ME" "$PROJECT" "$PWD/infra/local"

STAMP="$(date -u +%Y%m%dt%H%M%Sz)"
mkdir -p "$(dirname "$LOG")"
rm -f "$LOG"
(umask 077; : >"$LOG")
LOOK="$(mktemp -d "build/put-back/look.XXXXXX")"   # what the comparisons need; without a row of a table
DB="" OLD="" NEW="" SAVED="" MADE=no SWAPPED=no STOPPED=no

# $1 = a bash script for the container; then its arguments. pg_restore and pg_dump find the name of the superuser there.
inside() { docker compose -f "$REVENUEOS_COMPOSE_FILE" --env-file "$REVENUEOS_COMPOSE_ENV_FILE" exec -T postgres bash -c "set -euo pipefail; $1" _ "${@:2}"; }
sql() { inside 'exec psql -X -q -A -t -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$1"' "$1"; }  # $1 = database; SQL on stdin

# After a run that did not come to its end: delete the database that this run has made, and only that one, and look which names
# there are. In this order: the loading or the swap can still run in the container. The loading is ended. If a swap has both names
# already, PostgreSQL lets the DROP wait for its end; if not, that swap fails as a whole, because the new database is gone. So
# nothing can follow the look.
settle() {
  local there
  sql postgres <<<"DROP DATABASE IF EXISTS \"$NEW\" WITH (FORCE);" >>"$LOG" 2>&1 && MADE=no
  there="$(sql postgres <<<"SELECT count(*) FROM pg_database WHERE datname = '$OLD';" 2>>"$LOG")" || there="?"
  case "$there" in 0) SWAPPED=no ;; 1) SWAPPED=yes ;; *) SWAPPED=unknown ;; esac
}
UNKNOWN="the database does not answer, so it is not known which one is in place. Nothing is lost"

exec 3>&2   # Ctrl-C often comes while a command writes to the log. What a trap says would go there too, so it goes here
ended() {
  local code=$?
  trap - EXIT INT TERM
  rm -rf "$LOOK"
  if [[ $MADE == yes && $SWAPPED == no ]]; then
    settle
    [[ $MADE == no || $SWAPPED != no ]] || echo "$ME: the unfinished database $NEW is still there. It is not in use and can be deleted" >&3
  fi
  if [[ $STOPPED == yes ]]; then
    case $SWAPPED in
      no) echo "$ME: the present database is still in place${DB:+, $DB is as it was}. If you still want the copy, repeat the same command." ;;
      yes) echo "$ME: the copy is in place, the old one is kept as $OLD, and as the file $SAVED. Do NOT start 'make worker' yet. Read \"Put an old copy back\" in docs/runbooks/S04_LOCAL_UPGRADE.md first." ;;
      *) echo "$ME: $UNKNOWN: the state from before is in $DB or in $OLD, and in $SAVED. Start the database with 'make up', then ask for help before you start anything else." ;;
    esac >&3
  fi
  exit "$code"
}
trap ended EXIT
trap 'STOPPED=yes; echo "$ME: STOPPED by you. Wait a moment for the next line, it says which database is in place." >&3; exit 1' INT TERM

failed() {
  echo "  FAILED: $*" >&2
  grep -aE '^(psql:|pg_restore:|pg_dump:).*(error|ERROR|FATAL)' "$LOG" | cut -c1-300 | sort -u | tail -n 5 | sed 's/^/    /' >&2 || true
  if [[ $SWAPPED == no ]]; then echo "$ME: FAILED. Your present database $DB is as it was." >&2; fi
  exit 1
}

# ---- 1 every reason to stop ------------------------------------------------------------------------------------------------

inside 'pg_restore --list' <"$FILE" >"$LOOK/list" 2>>"$LOG" || refuse "the copy cannot be read. It is broken, or the database does not run (make up)"
DB="$(sed -n 's/^; *dbname: //p' "$LOOK/list")"
[[ "$DB" == "$REVENUEOS_DB" || "$DB" == "$REVENUEOS_TEST_DB" ]] || refuse "the copy is not one of $REVENUEOS_DB or $REVENUEOS_TEST_DB"
OLD="${DB}_old_$STAMP" NEW="${DB}_new_$STAMP"
echo "$ME: the copy $(basename "$FILE") goes into the place of the database $DB."

# All that a copy, or a database, holds, as one number. Only the lines that name the program or a random word are left out.
SAME="grep -avE '^(-- Dumped (from|by) |[\\\\](un)?restrict )' | sha256sum"
# The commands for the database itself. They name it, so the name is replaced.
of_the_database() {  # $1 = the name in the text, $2 = the name to write; the text on stdin
  python3 -I -c 'import re, sys
old, new = sys.argv[1:]
ident = "[a-z_][a-z0-9_]*"
known = (rf"CREATE DATABASE {old} WITH TEMPLATE = template0 [A-Za-z0-9_ =.\x27-]+;", rf"ALTER DATABASE {old} OWNER TO {ident};",
         rf"(REVOKE|GRANT) [A-Z,]+ ON DATABASE {old} (FROM|TO) (PUBLIC|{ident});")
for line in sys.stdin:
    if re.match(r"(CREATE|ALTER|COMMENT ON|SECURITY LABEL .*ON) DATABASE |(REVOKE|GRANT) .* ON DATABASE ", line):
        if not any(re.fullmatch(k, line.rstrip("\n")) for k in known):
            sys.exit("a command for the database that this program does not know: " + line.strip()[:200])
        print(re.sub(rf"\bDATABASE {old}\b", f"DATABASE {new}", line), end="")' "$1" "$2"
}

inside "pg_restore -f - | $SAME" <"$FILE" >"$LOOK/copy" 2>>"$LOG" \
  || refuse "the copy cannot be read to its end. Part of it is missing or broken. Take another copy"
inside 'pg_restore --create --schema-only -f -' <"$FILE" 2>>"$LOG" | of_the_database "$DB" "$NEW" >"$LOOK/database.sql" 2>>"$LOG" \
  || refuse "the copy holds a setting for the database itself that this program does not know"

there="$(sql postgres <<<"SELECT count(*) FROM pg_database WHERE datname = '$DB';" 2>>"$LOG")" || refuse "the database did not answer. Start it with: make up"
[[ "$there" == 1 ]] || refuse "there is no database $DB. Ask for help"
connected() {
  sql postgres <<<"SELECT string_agg(DISTINCT format('%s (%s)', usename, coalesce(nullif(application_name, ''), 'no name')), ', ')
                     FROM pg_stat_activity WHERE datname = '$DB' AND backend_type = 'client backend';" 2>>"$LOG"
}
who="$(connected)" || refuse "the database did not answer"
[[ -z "$who" ]] || refuse "a program is still connected to $DB: $who. Press Ctrl-C in every terminal with 'make api' or 'make worker', then repeat"

# Room for the new database and for its write-ahead log, and for the copy of the present state. A copy is compressed, about 1 to 8.
size_kb="$(sql postgres <<<"SELECT pg_database_size('$DB') / 1024;" 2>>"$LOG")" || refuse "the database did not answer"
file_kb=$(($(stat -c %s "$FILE") / 1024))
big_kb=$((size_kb > 8 * file_kb ? size_kb : 8 * file_kb))
need_kb=$((2 * big_kb + 65536))
free_kb="$(inside 'df -Pk "$PGDATA" | tail -n 1 | tr -s " " | cut -d " " -f 4' 2>>"$LOG" </dev/null)" || refuse "the free space of the database is not known"
((free_kb >= need_kb)) || refuse "too little space for the database: $((free_kb / 1024)) MB are free, and $((need_kb / 1024)) MB are needed. Make room, then repeat"
free_kb="$(df -Pk "$COPIES" | tail -n 1 | tr -s ' ' | cut -d ' ' -f 4)"
((free_kb >= size_kb + 16384)) || refuse "too little space in $COPIES: $((free_kb / 1024)) MB are free, and $((size_kb / 1024 + 16)) MB are needed. Make room, then repeat"

# ---- 2 the present state -----------------------------------------------------------------------------------------------------

kind=dev; [[ "$DB" == "$REVENUEOS_DB" ]] || kind=test
SAVED="$COPIES/before-put-back-$kind-$(date -u +%Y%m%dT%H%M%SZ).dump"
echo "- save the present state in $SAVED"
{ (umask 077; dump_database "$DB" >"$SAVED.part") && inside 'pg_restore -f /dev/null' <"$SAVED.part"; } 2>>"$LOG" \
  || { rm -f "$SAVED.part"; failed "the present state could not be saved"; }
mv "$SAVED.part" "$SAVED"
echo "  ok"

# ---- 3 load --------------------------------------------------------------------------------------------------------------------

echo "- load the old copy into a new database, $NEW"
MADE=yes
sql postgres <"$LOOK/database.sql" >>"$LOG" 2>&1 || failed "the new database could not be made"
if ! inside 'exec pg_restore --username "$POSTGRES_USER" --dbname "$1" --exit-on-error' "$NEW" <"$FILE" >>"$LOG" 2>&1; then
  role="$(grep -aoE 'role "[^"]+" does not exist' "$LOG" | head -n 1 || true)"
  [[ -z "$role" ]] || failed "the $role in this database server, and the copy needs it. On a new computer do steps 1 to 4 first"
  failed "the copy could not be loaded"
fi
echo "  ok"

# ---- 4 compare -----------------------------------------------------------------------------------------------------------------

echo "- compare the new database with the copy; look at the revision, the row rules and the roles"
inside "pg_dump --username \"\$POSTGRES_USER\" \"\$1\" | $SAME" "$NEW" </dev/null >"$LOOK/loaded" 2>>"$LOG" || failed "the new database could not be read"
cmp -s "$LOOK/copy" "$LOOK/loaded" || failed "the new database is not the same as the copy"
inside 'pg_dump --username "$POSTGRES_USER" --create --schema-only "$1"' "$NEW" </dev/null 2>>"$LOG" | of_the_database "$NEW" "$NEW" >"$LOOK/loaded.sql" 2>>"$LOG" \
  || failed "the rights on the new database could not be read"
cmp -s "$LOOK/database.sql" "$LOOK/loaded.sql" || failed "the rights on the new database are not those of the copy"
has="$(sql "$NEW" <<<"SELECT to_regclass('public.alembic_version') IS NOT NULL;" 2>>"$LOG")" || failed "the new database did not answer"
REVISION=none
if [[ "$has" == t ]]; then
  REVISION="$(sql "$NEW" <<<"SELECT string_agg(split_part(version_num, '_', 1), '+') FROM alembic_version;" 2>>"$LOG")" || failed "the revision could not be read"
fi
STAGE="$(stage_of "$REVISION")"
[[ "$STAGE" != unknown ]] || failed "the copy has the revision '$REVISION', and this copy of the code does not know it. Get the newest code first"
wrong="$(sql "$NEW" 2>>"$LOG" <<'SQL'
SELECT string_agg(what, '; ' ORDER BY what) FROM (
  SELECT format('table %s has no row rules in force', relname) FROM pg_class
   WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p') AND relname <> 'alembic_version'
     AND NOT (relrowsecurity AND relforcerowsecurity AND EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = pg_class.oid))
  UNION ALL
  SELECT format('the role %s is a superuser or passes the row rules', rolname) FROM pg_roles
   WHERE rolname IN ('revenueos_app', 'revenueos_owner', 'revenueos_relay', 'revenueos_purge', 'revenueos_monitor', 'revenueos_agent')
     AND (rolsuper OR rolbypassrls)) w (what);
SQL
)" || failed "the row rules and roles could not be read"
[[ -z "$wrong" ]] || failed "$wrong"
echo "  ok"

# ---- 5 swap --------------------------------------------------------------------------------------------------------------------

echo "- swap the names: $DB becomes $OLD, and the new database becomes $DB"
if ! sql postgres >>"$LOG" 2>&1 <<SQL
BEGIN;
ALTER DATABASE "$DB" RENAME TO "$OLD";
ALTER DATABASE "$NEW" RENAME TO "$DB";
COMMIT;
SQL
then
  # Both names or none. If docker was lost at the end, only the database knows which.
  settle
  case $SWAPPED in
    yes) ;;
    no) who="$(connected)" || who=""
        failed "the names could not be swapped${who:+: a program is connected to $DB: $who. Stop it, then repeat}" ;;
    *) failed "$UNKNOWN: the state from before is in $DB or in $OLD, and in $SAVED" ;;
  esac
fi
SWAPPED=yes
echo "  ok"

cat <<EOF
$ME: DONE. $DB holds the copy now ($STAGE, revision $REVISION).
  The state from before is still there twice: as the database $OLD, and as the file $SAVED.
  Do NOT start 'make worker' yet. The runbook says what the old copy brought back: docs/runbooks/S04_LOCAL_UPGRADE.md, "Going back".
EOF
