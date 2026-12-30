#!/usr/bin/env bash
# Revenue OS — rotate the LOCAL stack's role passwords (owner ruling Q-83 (ADR 1), S01-ratified §8.4; SR-04).
#
#   make rotate-local-passwords                      # == infra/local/rotate-local-passwords.sh
#   infra/local/rotate-local-passwords.sh [--all]    # --all: rotate every password, not only stale ones
#   infra/local/rotate-local-passwords.sh --disposable revenueos-rotatetest-<id> --env-file FILE
#                                                    # TESTS ONLY: a throwaway tmpfs project + env copy
#
# Replaces every password in infra/local/.env that reuses a public placeholder or any value found in
# this repository's history with a fresh random one (mode 600), applies the values to the running
# revenueos-local cluster with ALTER ROLE as the superuser over the container's Unix socket (Q-61 (ADR-Q2)
# operator path; SCRAM verifiers passed via the environment and psql \getenv, never argv), then checks
# over TCP that the owner/app/inspector/relay/purge/monitor/agent roles that exist accept the new values and
# refuse the old ones.
# Refuses any target other than the local compose project (CI, the gate project, other projects,
# another volume/port/image, a stack that another copy of this repository started). Idempotent: a re-run rotates nothing fresh and re-converges the roles.
# Details: infra/local/rotate_local_passwords.py. Never prints a password.
# Exit: 0 PASS, 1 a step or verification failed, 2 refused / prerequisite missing (nothing changed).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
me=rotate-local-passwords
command -v docker >/dev/null || { echo "$me: docker not found" >&2; exit 2; }
[[ -x .venv/bin/python ]] || { echo "$me: root .venv missing; run 'make bootstrap'" >&2; exit 2; }
# The local stack of another copy of this repository is left alone (SR-150): the new passwords would be in its database and only in
# the .env of this copy. A disposable project of the tests is not the local stack.
disposable=no
for arg in "$@"; do case "$arg" in --disposable|--disposable=*) disposable=yes ;; esac; done
if [[ "$disposable" == no ]]; then
  . infra/local/stack-folder.sh
  refuse_the_stack_of_another_folder "$me" revenueos-local "$ROOT/infra/local"
fi
mkdir -p infra/local/.state && chmod 700 infra/local/.state
exec 9>infra/local/.state/rotate-local-passwords.lock
flock -n 9 || { echo "$me: another rotation is running" >&2; exit 2; }
umask 077
.venv/bin/python -I infra/local/rotate_local_passwords.py "$@"
