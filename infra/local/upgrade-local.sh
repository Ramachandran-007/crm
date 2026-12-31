#!/usr/bin/env bash
# Revenue OS - bring the owner's own two local databases, the normal one (dev) and the one for tests, to S04.
#
#   make upgrade-status   == infra/local/upgrade-local.sh status   say where both databases are; changes nothing
#   make upgrade-local    == infra/local/upgrade-local.sh run      do what is missing, and check the result
#
# The guide for the owner is docs/runbooks/S04_LOCAL_UPGRADE.md. It also has the single commands that this script runs.
# `run` works from an empty database, from S01 (0002), S02 (0003) and S03 (0004), and the two databases need not be at the
# same place: it asks what is there and does only the rest. So
# after a failure the same command goes on, and on a finished stack it only compares the rights and changes nothing.
#
# What `run` does, in this order. Before each step it says what the step will change:
#   1 look for every reason to stop, before the first change: a program of ours that is still connected (an old relay
#     would quarantine the new events for good), a stack that another copy of this repository started, a public example password, a missing word of the owner
#   2 add the passwords that infra/local/.env does not have yet, random ones. An existing value is never changed
#   3 before-migration of the S03 and of the S04 operator step, each only if its role is missing, or cannot enter one of the
#     databases (an old copy that was put back does not know it); then lock-rights of the S04
#     step, for both databases, if one of them does not have the reviewed rights to advisory locks (SR-153)
#   4 for each database that is not at S04: a copy to infra/local/.state/ (git-ignored, mode 600), then `make migrate`
#     (that does the S02 operator steps too)
#   5 for each database: after-migration of S03 and S04, which only compares
#
# The owner's approval. Step 3 creates roles and changes rights, and both may be done here only after the owner has approved
# the pull request of that stage, or of SR-153. The operator steps look for the owner's word themselves and refuse without
# it. This script does not set it, does not look for it and does not say what it is. In 1 it asks each step that is needed,
# without giving it what it needs to go on: then the step can only refuse, and it says whether the word is missing.
#
# LOCAL stack only, never in CI. Passwords are never shown, and the log (mode 600) has none either.
# Exit: 0 done (status: nothing to do); 1 a step failed; 2 stopped, nothing was changed; 3 (status) an upgrade is needed.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ME=upgrade-local
PAGE=docs/runbooks/S04_LOCAL_UPGRADE.md
HEAD=0005
ENV_FILE=infra/local/.env
COPIES=infra/local/.state
LOG=build/upgrade-local/log.txt
[[ $# -eq 1 && "$1" =~ ^(status|run)$ ]] || { echo "usage: infra/local/upgrade-local.sh status | run" >&2; exit 2; }
[[ -z "${CI:-}${GITHUB_ACTIONS:-}" ]] || { echo "$ME: refused: this is for the owner's own computer, never for CI" >&2; exit 2; }
unset REVENUEOS_COMPOSE_ENV_FILE   # it could name another file
. infra/local/local-databases.sh
[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || { echo "$ME: refused: $ENV_FILE is missing or not a plain file" >&2; exit 2; }

# One line for database $1: revision, missing roles, programs that are connected.
ask() {
  infra/local/run-with-env.sh --stack local --db "$1" --dsns app .venv/bin/python -I -c 'import os, psycopg
db = psycopg.connect(os.environ["REVENUEOS_APP_DATABASE_URL"], connect_timeout=10)
one = lambda sql: [row[0] for row in db.execute(sql)]
there = one("SELECT to_regclass($$public.alembic_version$$) IS NOT NULL")[0]
revision = "+".join(row.split("_")[0] for row in one("SELECT version_num FROM alembic_version")) if there else ""  # 0003_s02_events
# Here, not only in the server: an old copy that was put back does not know the logins that were made after it.
roles = one("SELECT rolname FROM pg_roles WHERE has_database_privilege(oid, current_database(), $$CONNECT$$) "
            "AND has_schema_privilege(oid, $$public$$, $$USAGE$$)")
missing = [stage for stage, role in (("s03", "revenueos_monitor"), ("s04", "revenueos_agent")) if role not in roles]
running = one("SELECT DISTINCT usename FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND usename IN "
              "($$revenueos_app$$, $$revenueos_relay$$, $$revenueos_monitor$$, $$revenueos_agent$$) ORDER BY 1")
print(revision or "none", ",".join(missing) or "-", ",".join(running) or "-")'
}
name_of() { if [[ "$1" == dev ]]; then echo "your database"; else echo "your test database"; fi; }
declare -A at=([dev]="?" [test]="?")
missing="?" running="?" rights="?"   # rights: - as reviewed, or missing
# Has database $1 the reviewed rights to advisory locks? 0 yes; 1 no; 2 no answer.
ask_rights() {
  infra/local/run-with-env.sh --stack local --db "$1" --dsns app .venv/bin/python -I -c 'import sys
from revenueos_persistence.role_catalog import main
sys.exit(main(["lock-rights"]))'
}
look() {
  local db line revision others lacks rc
  running=- rights=- missing=-
  for db in dev test; do
    line="$(ask "$db" 2>/dev/null)" || return 1
    read -r revision lacks others <<<"$line"
    missing="$(tr , '\n' <<<"$missing,$lacks" | sed '/^-$/d' | sort -u | paste -sd,)"   # what one of the two databases lacks
    at[$db]="$revision"
    [[ "$others" == - ]] || running="$others"
    rc=0; ask_rights "$db" >/dev/null 2>&1 || rc=$?
    case $rc in 0) ;; 1) rights=missing ;; *) return 1 ;; esac
  done
  missing="${missing:--}"
}
say_where() {
  echo "  Your database:       $(stage_of "${at[dev]}") (revision ${at[dev]})"
  echo "  Your test database:  $(stage_of "${at[test]}") (revision ${at[test]})"
  [[ "$rights" == - ]] || echo "  The step for the advisory locks (SR-153) is missing."
}

no_answer() { echo "$ME: STOPPED, nothing was changed: the database did not answer. Start it with: make up" >&2; exit 2; }
failed() {
  echo "  FAILED: $1. The last lines of $LOG:" >&2
  tail -n 15 "$LOG" | sed 's/^/    /' >&2
  if look; then echo "Where your databases are now:" >&2; say_where >&2; else echo "The database does not answer now." >&2; fi
  echo "$ME: FAILED. What to do: $PAGE, \"If it stops\"" >&2
  exit 1
}
# Without any value of a password in the env file and without the login of a URL. If it can't read the file, it writes nothing.
without_passwords() {
  python3 -I -c 'import re, sys
values = re.findall(r"^[A-Z0-9_]*PASSWORD=(.+)$", open(sys.argv[1], encoding="utf-8").read(), re.M)
for line in sys.stdin:
    for value in sorted(values, key=len, reverse=True):
        line = line.replace(value.strip(), "(password)")
    sys.stdout.write(re.sub(r"://[^/@\s]+@", "://(login)@", line))
    sys.stdout.flush()' "$ENV_FILE"
}
# $1 = what it will change, in words; then the command. Its output goes to the log.
step() {
  local what="$1"; shift
  echo "- $what"
  printf '\n== %s\n' "$what" >>"$LOG"
  { "$@" 2>&1 | without_passwords >>"$LOG"; } || failed "$what"
  echo "  ok"
}
# Step $2 of the operator script of $1, without a password and without the names of the databases: it can only refuse, before it
# connects to anything.
ask_operator() {
  env -u REVENUEOS_MONITOR_PASSWORD -u REVENUEOS_AGENT_PASSWORD -u REVENUEOS_DB -u REVENUEOS_TEST_DB \
    REVENUEOS_ENV=local COMPOSE_PROJECT_NAME=revenueos-local "infra/local/$1-operator.sh" "$2" 2>&1 || true
}
role_of() { if [[ "$1" == s03 ]]; then echo revenueos_monitor; else echo revenueos_agent; fi; }
operator() { infra/local/run-with-env.sh --stack local --db "$1" --dsns "$2-operator" "infra/local/$2-operator.sh" "$3"; }
copy_of() {
  local file="$COPIES/before-s04-$1-$(date -u +%Y%m%dT%H%M%SZ).dump"
  mkdir -p "$COPIES" && chmod 700 "$COPIES"
  (umask 077; infra/local/run-with-env.sh --stack local --db "$1" bash -c '
    db="$REVENUEOS_DB"; [[ "$1" == dev ]] || db="$REVENUEOS_TEST_DB"
    . infra/local/local-databases.sh
    dump_database "$db"' _ "$1" >"$file.part") \
    && [[ -s "$file.part" ]] && mv "$file.part" "$file" && echo "copy: $file"
}
add_passwords() {
  python3 -I - "$ENV_FILE" <<'PY'
import os, re, secrets, sys, tempfile
path = sys.argv[1]
text = before = open(path, encoding="utf-8").read()
for role in ("RELAY", "PURGE", "MONITOR", "AGENT"):
    key = f"REVENUEOS_{role}_PASSWORD"
    if re.search(rf"^{key}=.+$", text, re.M):
        continue  # an existing value is never changed
    line = f"{key}={secrets.token_hex(24)}\n"
    if re.search(rf"^{key}=$", text, re.M):
        text = re.sub(rf"^{key}=\n?", line, text, flags=re.M)
    else:
        text += ("" if text.endswith("\n") else "\n") + line
    print("added:", key)
if text != before:
    fd, new = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".env.")  # mode 600
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(new, path)
PY
}

look || no_answer
echo "Where your databases are:"
say_where
[[ "$(stage_of "${at[dev]}") $(stage_of "${at[test]}")" != *unknown* ]] \
  || { echo "$ME: STOPPED, nothing was changed: this revision is newer than this copy of the code. Get the newest code first" >&2; exit 2; }
done_already=no
[[ "${at[dev]} ${at[test]} $missing $rights" != "$HEAD $HEAD - -" ]] || done_already=yes
if [[ "$1" == status ]]; then
  if [[ $done_already == yes ]]; then echo "Nothing to do: both are at S04."; exit 0; fi
  if [[ "${at[dev]} ${at[test]} $missing" == "$HEAD $HEAD -" ]]; then
    echo "Only the step for the advisory locks is needed. Nothing was changed. How to do it: $PAGE"
  else
    echo "An upgrade to S04 is needed. Nothing was changed. How to do it: $PAGE"
  fi
  exit 3
fi

infra/local/run-with-env.sh --stack local check-folder || exit 2   # the stack of another copy of this repository (SR-150)
stop_here() { echo "$ME: STOPPED, nothing was changed: $*" >&2; exit 2; }
if [[ $done_already == no ]]; then
  [[ "$running" == - ]] || stop_here "a program of this project is still running (database login: $running). Press Ctrl-C in every terminal with 'make api' or 'make worker', then repeat"
  if grep -qE '^REVENUEOS_(MONITOR|AGENT)_PASSWORD=.*(example-|not-a-secret)' "$ENV_FILE"; then
    stop_here "$ENV_FILE has a public example password for a new role. Run this first: make rotate-local-passwords"
  fi
  unsaid=""
  for stage in s03 s04; do
    [[ ",$missing," == *",$stage,"* ]] || continue
    said="$(ask_operator "$stage" before-migration)"
    case "$said" in
      *"not said yet that the ${stage^^} pull request is approved"*) unsaid+="${unsaid:+ and }${stage^^}" ;;
      *"_PASSWORD is not set"*) ;;
      *) stop_here "infra/local/$stage-operator.sh gave an answer that this script does not know" ;;
    esac
  done
  if [[ "$rights" != - ]]; then
    said="$(ask_operator s04 lock-rights)"
    case "$said" in
      *"not said yet that the pull request of SR-153 is approved"*) unsaid+="${unsaid:+ and }SR-153" ;;
      *"must be set to safe names"*) ;;
      *) stop_here "infra/local/s04-operator.sh gave an answer that this script does not know" ;;
    esac
  fi
  [[ -z "$unsaid" ]] || stop_here "the owner has not said yet that the pull request of $unsaid is approved. See $PAGE, step 3"
fi

mkdir -p "$(dirname "$LOG")"
rm -f "$LOG"
(umask 077; : >"$LOG")
if [[ $done_already == no ]]; then
  step "$ENV_FILE: add a random password for each new role that has none; what is there stays" add_passwords
  for stage in s03 s04; do
    [[ ",$missing," == *",$stage,"* ]] || continue
    step "make the database role $(role_of "$stage") of ${stage^^}, or let it into both databases again" operator dev "$stage" before-migration
  done
  if [[ "$rights" != - ]]; then
    step "both databases: only the roles revenueos_app and revenueos_owner may take advisory locks (SR-153)" operator dev s04 lock-rights
  fi
  for db in dev test; do
    [[ "${at[$db]}" != "$HEAD" ]] || continue
    step "$(name_of $db): save a copy in $COPIES" copy_of "$db"
    step "$(name_of $db): new tables and columns, from $(stage_of "${at[$db]}") to S04; your rows stay" make --no-print-directory migrate STACK=local "DB=$db"
  done
fi
for db in dev test; do
  for stage in s03 s04; do
    step "$(name_of $db): compare all roles and rights with the reviewed list of ${stage^^}; changes nothing" operator "$db" "$stage" after-migration
  done
done
look && [[ "${at[dev]} ${at[test]} $missing $rights" == "$HEAD $HEAD - -" ]] || failed "the last look"
if [[ $done_already == yes ]]; then
  echo "$ME: DONE. Both databases were at S04 already. Nothing was changed."
else
  echo "$ME: DONE. Both databases are at S04. What was in them is still there."
fi
