#!/usr/bin/env bash
# Revenue OS — S01 failure-injection gate (local G4 of docs/evidence/S01_GATE.md §1) on the THROWAWAY
# stack only (S01-ratified §8.5: FI 5/5 with the restart tests on a throwaway PostgreSQL with persistent
# storage, never the shared local or gate stacks; Q-100 (SRQ-3) probe chain only there).
#
#   make gate-fi         # == infra/local/gate-fi.sh all : the three parts beside each other, each on its own stack
#   make gate-fi-base    # == infra/local/gate-fi.sh base: S01, S02 and the S03 schema
#   make gate-fi-s03     # == infra/local/gate-fi.sh s03 : the real S03 processes (kill tests W1 to W12, outages, monitor)
#   make gate-fi-s04     # == infra/local/gate-fi.sh s04 : the model call: crash and race tests of S04
#
# Which module belongs to which part, and how many tests each has: FI_PARTS in tests/ci/check_gate_report.py.
# A part without a module is a FAIL before anything starts: nothing was tested.
# In CI each part is a job of its own, on a machine of its own; ``all`` is refused there.
#
# Steps (each through tests/fixtures/fi_stack.sh, which keeps every refusal: project ^revenueos-fi...,
# never the dev/gate ports, profile local/test, never `down -v`, CI only on a GitHub-hosted runner with
# REVENUEOS_FI_ALLOW_CI=1 and the default project, see fi_stack.sh):
#   1  fi_stack.sh up      (own project revenueos-fi, 127.0.0.1:25441, named volume revenueos-fi_pgdata; on a
#                           developer's machine part s03: revenueos-fi-s03, :25442, APIs :28103 and :28104,
#                           part s04: revenueos-fi-s04, :25443, APIs :28105 and :28106;
#                           migrate, seed, inspector, Q-100 probe chain, API :28101, faulty API :28102)
#   2  fi_stack.sh run -- pytest <the modules of the part> -rA   (gate mode via qa_gate_env.sh)
#   3  copy the two API logs into build/gate-fi/PART/ (never the stack's throwaway credentials file)
#   4  fi_stack.sh down    (ALWAYS, also after a failure: APIs stopped, probe roles dropped + verified 0,
#                           containers 0, only revenueos-fi_pgdata removed, state dir deleted)
#   5  result check (tests/ci/check_gate_report.py fi --part PART): 0 failed / errors / skipped / excluded, every module
#      of the part with its exact number of passed tests, and no module that is in no part
#
# Exit codes: 0 PASS; 1 FAIL (any step, the teardown or the result check); 2 prerequisite missing.
# Outputs (git-ignored): build/gate-fi/PART/{fi-up,fi-run,fi-down}.log, fi-junit.xml, api.log, faulty.log.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PART="${1:-all}"
case "$PART" in all|base|s03|s04) ;; *) echo "usage: $0 [all|base|s03|s04]" >&2; exit 2 ;; esac

if [[ "$PART" == all ]]; then
  if [[ -n "${CI:-}" || -n "${GITHUB_ACTIONS:-}" ]]; then
    echo "gate-fi: refusing 'all' in CI: each part has a job of its own" >&2; exit 2
  fi
  part() { infra/local/gate-fi.sh "$1" 2>&1 | sed -u "s/^/[$1] /"; }  # pipefail: the part's own exit code counts
  part base & base=$!
  part s03 & s03=$!
  part s04 & s04=$!
  rc=0
  wait "$base" || { rc=1; echo "gate-fi: part base: FAIL" >&2; }
  wait "$s03" || { rc=1; echo "gate-fi: part s03: FAIL" >&2; }
  wait "$s04" || { rc=1; echo "gate-fi: part s04: FAIL" >&2; }
  if ((rc)); then echo "== gate-fi RESULT: FAIL (see build/gate-fi/)"; else echo "== gate-fi RESULT: PASS (all parts)"; fi
  exit "$rc"
fi

ART="build/gate-fi/$PART"
FI=tests/fixtures/fi_stack.sh
PROJECT=revenueos-fi              # the default project: the only one fi_stack.sh accepts in CI
if [[ "$PART" != base && -z "${CI:-}" && -z "${GITHUB_ACTIONS:-}" ]]; then  # beside part base on one machine
  PROJECT="revenueos-fi-$PART"
  . infra/local/test-ports.sh
  pg="FI_${PART^^}_PG_PORT" api="FI_${PART^^}_API_PORT" faulty="FI_${PART^^}_FAULTY_PORT"
  export REVENUEOS_FI_PG_PORT="${!pg}" REVENUEOS_FI_API_PORT="${!api}" REVENUEOS_FI_FAULTY_PORT="${!faulty}"
fi
STATE="build/fi/$PROJECT"
JUNIT="$ART/fi-junit.xml"

need() { echo "gate-fi $PART: prerequisite missing: $*" >&2; exit 2; }
step() { printf '\n== gate-fi %s [%s] %s\n' "$PART" "$(date -u +%H:%M:%SZ)" "$*"; }

step "0. prerequisites"
[[ -x "$FI" ]] || need "$FI missing or not executable"
[[ -x tests/.venv/bin/pytest ]] || need "tests/.venv missing: run 'make bootstrap'"
[[ -z "${REVENUEOS_FI_PROJECT:-}" || "$REVENUEOS_FI_PROJECT" == "$PROJECT" ]] \
  || need "REVENUEOS_FI_PROJECT='$REVENUEOS_FI_PROJECT': this part uses the project $PROJECT only"
export REVENUEOS_FI_PROJECT="$PROJECT"
mkdir -p "$ART"
rm -f "$ART"/*.log "$ART"/*.xml
modules="$(tests/.venv/bin/python -I tests/ci/check_gate_report.py fi-modules --part "$PART")" && [[ -n "$modules" ]] \
  || { step "RESULT: FAIL (no module to run)"; exit 1; }
mapfile -t modules <<<"$modules"
echo "commit: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
echo "context: CI=${CI:-} GITHUB_ACTIONS=${GITHUB_ACTIONS:-} RUNNER_ENVIRONMENT=${RUNNER_ENVIRONMENT:-} REVENUEOS_FI_ALLOW_CI=${REVENUEOS_FI_ALLOW_CI:-}"

rc=0
# `up` got past its refusals and preflight (it logs step 1 right before creating anything). Only then is
# there something of OURS to tear down; a refused `up`, or one that found the project already in use,
# leaves everything as it was.
started() { [[ -f "$ART/fi-up.log" ]] && grep -q '^== fi_stack \[[0-9:Z]*\] 1\. PostgreSQL' "$ART/fi-up.log"; }
teardown() {
  local trc=$?
  trap - EXIT
  if started; then
    for n in api faulty; do [[ -f "$STATE/$n.log" ]] && cp "$STATE/$n.log" "$ART/$n.log"; done
    step "4. fi_stack.sh down (always)"
    if "$FI" down 2>&1 | tee "$ART/fi-down.log"; then :; else
      echo "gate-fi: FAIL: teardown of $PROJECT incomplete (see $ART/fi-down.log)" >&2; rc=1
    fi
  fi
  ((trc == 0)) || rc=1
  if ((rc)); then step "RESULT: FAIL (see $ART/)"; exit 1; fi
  step "RESULT: PASS"
  exit 0
}
trap teardown EXIT

step "1. fi_stack.sh up (throwaway project $PROJECT)"
set +e
"$FI" up 2>&1 | tee "$ART/fi-up.log"
up_rc=${PIPESTATUS[0]}
set -e
((up_rc == 0)) || { echo "gate-fi: FAIL: fi_stack.sh up exited $up_rc" >&2; exit 1; }

step "2. the modules of part $PART, gate mode, on $PROJECT only"
set +e
"$FI" run -- tests/.venv/bin/pytest "${modules[@]}" -rA -p no:cacheprovider \
  -o junit_suite_name=revenueos-s01-fi --junitxml="$JUNIT" 2>&1 | tee "$ART/fi-run.log"
run_rc=${PIPESTATUS[0]}
set -e
echo "gate-fi: suite exit status $run_rc"
((run_rc == 0)) || rc=1

step "3. result check (0 failed / errors / skipped / excluded; every module of the part with its pinned count)"
tests/.venv/bin/python -I tests/ci/check_gate_report.py fi --part "$PART" --junit "$JUNIT" --log "$ART/fi-run.log" || rc=1
# teardown (step 4) and the RESULT line run from the EXIT trap
