#!/usr/bin/env bash
# Revenue OS — S01 failure-injection gate (local G4 of docs/evidence/S01_GATE.md §1) on the THROWAWAY
# stack only (S01-ratified §8.5: FI 5/5 with the restart tests on a throwaway PostgreSQL with persistent
# storage, never the shared local or gate stacks; Q-100 (SRQ-3) probe chain only there).
#
#   make gate-fi                      # == infra/local/gate-fi.sh
#
# Steps (each through tests/fixtures/fi_stack.sh, which keeps every refusal: project ^revenueos-fi...,
# never the dev/gate ports, profile local/test, never `down -v`, CI only on a GitHub-hosted runner with
# REVENUEOS_FI_ALLOW_CI=1 and the default project, see fi_stack.sh):
#   1  fi_stack.sh up      (own project revenueos-fi, 127.0.0.1:55441, named volume revenueos-fi_pgdata;
#                           migrate, seed, inspector, Q-100 probe chain, API :58101, faulty API :58102)
#   2  fi_stack.sh run -- pytest tests/failure_injection tests/throwaway -rA   (gate mode via qa_gate_env.sh)
#   3  copy the two API logs into build/gate-fi/ (never the stack's throwaway credentials file)
#   4  fi_stack.sh down    (ALWAYS, also after a failure: APIs stopped, probe roles dropped + verified 0,
#                           containers 0, only revenueos-fi_pgdata removed, state dir deleted)
#   5  result check (tests/ci/check_gate_report.py fi): 0 failed / errors / skipped / excluded, and every
#      module under tests/failure_injection and tests/throwaway passed
#
# Exit codes: 0 PASS; 1 FAIL (any step, the teardown or the result check); 2 prerequisite missing.
# Outputs (git-ignored): build/gate-fi/{fi-up,fi-run,fi-down}.log, fi-junit.xml, api.log, faulty.log.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

ART=build/gate-fi
FI=tests/fixtures/fi_stack.sh
PROJECT=revenueos-fi              # the default project: the only one fi_stack.sh accepts in CI
STATE="build/fi/$PROJECT"
JUNIT="$ART/fi-junit.xml"

need() { echo "gate-fi: prerequisite missing: $*" >&2; exit 2; }
step() { printf '\n== gate-fi [%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

step "0. prerequisites"
[[ -x "$FI" ]] || need "$FI missing or not executable"
[[ -x tests/.venv/bin/pytest ]] || need "tests/.venv missing: run 'make bootstrap'"
[[ -z "${REVENUEOS_FI_PROJECT:-}" || "$REVENUEOS_FI_PROJECT" == "$PROJECT" ]] \
  || need "REVENUEOS_FI_PROJECT='$REVENUEOS_FI_PROJECT': make gate-fi uses the default project $PROJECT only"
export REVENUEOS_FI_PROJECT="$PROJECT"
mkdir -p "$ART"
rm -f "$ART"/*.log "$ART"/*.xml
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

step "2. failure injection (FI 5/5) + Q-100 (SRQ-3), gate mode, on $PROJECT only"
set +e
"$FI" run -- tests/.venv/bin/pytest tests/failure_injection tests/throwaway -rA -p no:cacheprovider \
  -o junit_suite_name=revenueos-s01-fi --junitxml="$JUNIT" 2>&1 | tee "$ART/fi-run.log"
run_rc=${PIPESTATUS[0]}
set -e
echo "gate-fi: suite exit status $run_rc"
((run_rc == 0)) || rc=1

step "3. result check (0 failed / errors / skipped / excluded; every FI and throwaway module passed)"
tests/.venv/bin/python -I tests/ci/check_gate_report.py fi --junit "$JUNIT" --log "$ART/fi-run.log" \
  --require-module tests/failure_injection --require-module tests/throwaway || rc=1
# teardown (step 4) and the RESULT line run from the EXIT trap
