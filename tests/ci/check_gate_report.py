#!/usr/bin/env python3
"""Result check for the gate runs (``make gate-s01`` / ``make gate-fi``; S01-ratified §8.5, §8.6).

Reads the pytest JUnit XML and the pytest log of ONE gate run and fails unless the run is a clean gate
result. Used by ``infra/local/gate-s01.sh`` and ``infra/local/gate-fi.sh``, so the developer and CI apply
the same rule.

What pytest emits for a Q-98 (SRQ-1) named exclusion (checked on pytest 9.2, xunit2): the root conftest
reports it with outcome ``skipped`` (never ``passed``), category ``excluded`` in the terminal summary
(``N passed, 3 excluded``), and in the JUnit a ``<skipped type="pytest.skip" message="EXCLUDED (S01-SEC-80,
<ruling>): BLOCKED: <reason>">``. JUnit has no "excluded" outcome, so a reader could take it for an
ordinary skip. In gate mode an ordinary skip is a FAILURE (SR-06), so this check makes the artifact
unambiguous by enforcing: **every** ``<skipped>`` in a gate JUnit is one of the ids in
``tests/gate_exclusions.toml``, carries the ``EXCLUDED (`` message with that entry's row and exact
BLOCKED reason, and the set of such ids equals the file's ids exactly.

``s01`` mode (``make gate-s01``):
  * JUnit: 0 failures, 0 errors; ``skipped`` == number of exclusion entries; each exclusion id appears
    exactly once, as a ``<skipped>`` with message ``EXCLUDED (<row id>, ...): BLOCKED: <blocked_reason>``,
    and with no ``<failure>``/``<error>``; no other testcase is skipped, failed or errored; > 0 passed.
  * Log: the final summary line is exactly ``<passed> passed, <n> excluded in ...`` (no failed, skipped,
    error, xfailed, xpassed or deselected part; a ``N warnings`` part is ignored), with the same numbers as
    the JUnit;
    the "gate exclusions" section reports ``EXCLUDED: <n>`` and lists exactly the file's ids.
  * Compensating control bound to THIS run (SR-30, SR-36): the test references parsed from each entry's
    ``compensating_control`` (``tests/<module>.py::<test>``; a ``::<test>`` shorthand belongs to the module
    named last before it) equal the keys of the pinned S01_COMPENSATING_CASES, and each matches exactly
    its pinned number of testcases in the JUnit, all PASSED. An unparseable, removed or extra reference,
    or a missing, skipped, failed, errored, removed or added testcase fails the check, naming the reference.
  * Completeness floor (SR-30, SR-35): every required module (S01_REQUIRED_MODULES plus every
    ``test_*.py`` / ``*_test.py`` under ``tests/`` outside the ignored FI directories) has >= 1 PASSED
    testcase, and passed >= S01_MIN_PASSED (the reviewed count). No testcase id appears twice (SR-37).
    All of this is defined in ONE block below, with the derivation of the minimum.
  * Writes ``--report`` (human-readable list: id, row, ruling, compensating control, expiry, JUnit
    message) and prints it, so the EXCLUDED list is in the CI log and in the artifacts.
``fi`` mode (``make gate-fi``, in three parts: ``--part base``, ``s03`` and ``s04``): 0 failures, errors and skipped,
  nothing EXCLUDED; the summary line is exactly ``<passed> passed in ...``.
  Completeness floor (SR-105): passed >= the reviewed count of the part, every module of the part (FI_PARTS) has
  exactly its pinned number of PASSED testcases, no other module is in the run, and no testcase id appears
  twice. Every test module on disk under tests/failure_injection and tests/throwaway belongs to a part, so a
  new module cannot be left out of all. A part that names no module is never clean. Defined in ONE block below, with the derivation.
``fi-modules`` prints the modules of a part (exit 1 if there is none). ``infra/local/gate-fi.sh`` gives exactly these to pytest.
Both modes: tests written before their product code are files ``tests/**/pending_sNN_*.py``, which pytest does not
  collect. They are printed as NOT RUN, and none may be left once docs/evidence has the gate record of that stage.

Exit codes: 0 clean; 1 the run is not a clean gate result (every reason is printed); 2 unreadable input.

Usage:
  check_gate_report.py s01 --junit X.xml --log X.log [--exclusions tests/gate_exclusions.toml] [--report OUT]
  check_gate_report.py fi --part s03 --junit X.xml --log X.log
  check_gate_report.py fi-modules --part s03
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))
from revenueos_gate import GATE_RECORD_RE, ExclusionError, ExclusionSet, parse_exclusions  # noqa: E402

SUMMARY_RE = re.compile(r"^=*\s*(?P<body>\d+ [a-z]+(?:, \d+ [a-z]+)*) in [\d.]+s\b")
EXCLUDED_COUNT_RE = re.compile(r"^EXCLUDED: (\d+)$")
EXCLUDED_ID_RE = re.compile(r"^EXCLUDED (tests/\S+)$")

# ==== S01 completeness floor (SR-30) ==============================================================
# THE one place that defines how much of the suite an s01 gate run must contain. A clean gate result
# proves nothing failed, errored or was skipped; this floor also proves the suite was not silently
# shrunk (a module dropped by a ``collect_ignore``, an ``--ignore``, a rename, or deleted testcases).
# Changing either value is a reviewed change (security reviewer, D-07): lower it only together with the
# reviewed removal of tests, raise it when the reviewed suite grows.
#
# 1. Required modules: each must contribute >= 1 PASSED testcase to the JUnit. The required set is
#    S01_REQUIRED_MODULES (pinned, so deleting or renaming a listed module fails the gate until this list
#    is changed in review) UNION every test module (``test_*.py`` or ``*_test.py``, pytest's default
#    ``python_files``; SR-38) found under ``tests/`` outside the directories the s01 run ignores (so a NEW
#    module that is ``--ignore``d or ``collect_ignore``d also fails). The pinned list is the 38 modules of
#    the reviewed S01 gate run (S01_SECURITY_REVIEW §11.3 R2/R3, §12.3 R3) plus the 14 that S02 added and ``test_demo_s02.py`` (SR-114).
# 2. Minimum passed: S01_MIN_PASSED = the REVIEWED passed count of ``make gate-s01`` on the commit under
#    test, with NO margin (ruling S01_SECURITY_REVIEW §12.5(1), condition C1 / SR-35). Derivation: the
#    reviewer reproduced ``1273 passed, 3 excluded`` on ``b3a77b9`` + the SR-30 diff (§12.3 R3; QA R43);
#    the SR-35/SR-36 round adds 13 self-testcases (52 -> 65) to ``tests/ci/test_gate_report.py``, so the
#    count is 1273 + 13 = 1286, to be confirmed by the reviewer's re-run (§12.6 C4). Gate mode allows no
#    skip and the 3 exclusions are the only non-passes, so for a given tree passed = collected - 3 exactly;
#    any other number in a clean run means the tree differs from the one reviewed. The only
#    environment-dependent parametrization (§12.4, measured by QA and the reviewer) is the 12
#    ``infra-env-port-*`` refusal cases of ``tests/ci/test_fi_stack_refusals.py``, whose ports are read
#    from ``infra/local/.env``; every gate run has that file (``run-with-env.sh`` needs it; the CI jobs
#    copy ``.env.example``, which has the same two port keys), and because the floor equals the reviewed
#    count, a run missing those 12 cases fails, naming the count. (An earlier floor of 1248 sat below the
#    tree under review and did NOT catch that, nor 25 removed testcases: §12.1 SR-35, probes P10/P14/P15/P17.)
#    S02 raises the floor from 1286 to 1706: 38 S01 modules with 1301 passed (none lost a testcase; 15 were
#    added) and 14 new modules with 405. Per module: ``REAL_SHAPE`` in ``test_gate_report.py``.
#    Then from 1706 to 1715: 8 self-testcases of the FI floor (SR-105; ``test_gate_report.py`` 65 -> 73) and 1
#    testcase of row S02-SEC-37 (``test_s02_tenant.py`` 28 -> 29). Counted by collection (1718 - 3 exclusions).
#    Then from 1715 to 1721: 6 self-testcases of the exclusion rules for S02 (S02-ratified §6, D-52;
#    ``test_gate_exclusions.py`` 48 -> 54).
#    Then from 1721 to 1755: 34 self-testcases of the gate record names (SR-106; the same module 54 -> 88).
#    Then from 1755 to 1758: 3 testcases for S02-SEC-26 and -40 (S02-T14; tests/security/unit/test_s02_units.py 10 -> 13).
#    Then from 1758 to 1794: 27 self-testcases of the gate record names (SR-108; ``test_gate_exclusions.py`` 88 -> 115)
#    and the 9 of the new module ``test_demo_s02.py`` (SR-114). Counted by collection (1797 - 3 exclusions).
#    Then from 1794 to 1797: 3 testcases of SR-125 (``test_demo_s02.py`` 9 -> 12).
#    S03: from 1797 to 2361. New modules: ``test_s03_source_checks.py`` 441, ``test_demo_s03.py`` 24,
#    ``test_contracts_s03.py`` 12, ``test_s03_histscan.py`` 12, ``test_s03_replay.py`` 3 and ``test_s03_schema.py`` 2.
#    More testcases: ``test_gate_exclusions.py`` 115 -> 134 (D-58), ``test_demo_s02.py`` 12 -> 24 (the demo's own
#    Temporal), ``test_gate_report.py`` 73 -> 90 (pending tests, the two parts of gate-fi), ``test_db_roles.py``
#    12 -> 14, ``test_s02_app_role.py`` 44 -> 45, ``test_check_migrations_reviewed.py`` 36 -> 55.
#    Counted by collection (2364 - 3 exclusions).
#    Then from 2361 to 2457 (SR-131 and the parts of the hosted job): new modules ``test_check_ports.py`` 70 and
#    ``test_ci_test_parts.py`` 24; ``test_s03_source_checks.py`` 441 -> 443. Counted by collection (2460 - 3 exclusions).
#    S04: from 2457 to 2572 (skeleton, S04-A1): new module ``test_s04_source_checks.py`` 108; ``test_ci_test_parts.py`` 24 -> 28
#    and ``test_s03_source_checks.py`` 443 -> 446 (three more packages). Counted by collection (2575 - 3 exclusions).
#    Then from 2572 to 3139 (S04-A10, SR-141, and the first tests of QA and of the contract): ``test_check_ports.py``
#    70 -> 154, ``test_s04_source_checks.py`` 108 -> 150, ``test_gate_report.py`` 90 -> 93, ``test_gate_exclusions.py``
#    134 -> 154 (D-67); new modules ``test_s04_answers.py`` 395 and ``test_contracts_s04.py`` 23. Counted by collection
#    (3142 - 3 exclusions).
#    Then from 3139 to 3297 (S04-A11): new module ``test_s04_policy.py`` 151; ``test_s04_answers.py`` 395 -> 399 (SR-143),
#    ``test_db_roles.py`` 14 -> 16 (the agent role), ``test_s04_source_checks.py`` 150 -> 151 (the second pin of the release).
#    Counted by collection (3300 - 3 exclusions).
#    Then from 3297 to 3329: ``test_s03_source_checks.py`` 446 -> 464 (operator steps of the agent role), ``test_s04_source_checks.py``
#    151 -> 164 (SR-144), ``test_gate_report.py`` 93 -> 94 (the pending files of the tree).
#    Then from 3329 to 3364: ``test_s03_source_checks.py`` 464 -> 499 (the one-writer check). Counted by collection (3367 - 3 exclusions).
#    Then from 3364 to 3448: ``test_s03_source_checks.py`` 499 -> 571 (the histories and names of S04, the agent role before ``make worker``), ``test_s03_histscan.py`` 12 -> 24
#    (the patch names of S04). Counted by collection (3451 - 3 exclusions).
#    Then from 3448 to 3477: new module ``test_demo_s04.py`` 29. Counted by collection (3480 - 3 exclusions).
#    Then from 3477 to 3488: ``test_s03_source_checks.py`` 571 -> 582 (who may run a step on the local stack, 11 negative cases).
#    Then from 3488 to 3598: new module ``test_local_stack_guard.py`` 108; ``test_s03_source_checks.py`` 582 -> 584 (``make worker`` on the stack of
#    another folder, and the stand-in for run-with-env.sh ends when it does not know a command).
#    Then from 3598 to 3623: new module ``test_upgrade_local.py`` 25. Counted by collection (3626 - 3 exclusions).
#    Then from 3623 to 3636: ``test_ci_test_parts.py`` 28 -> 36, ``test_check_migrations_reviewed.py`` 55 -> 58 (0005), ``test_s03_source_checks.py``
#    584 -> 585 and ``test_s04_source_checks.py`` 164 -> 165 (no library for tracing). Counted by collection (3639 - 3 exclusions).
#    Then from 3636 to 3639: new module ``test_scratch_identity.py`` 3 (two threads that open checked connections). Counted by collection
#    (3642 - 3 exclusions).
#    Then from 3639 to 3744 (SR-153): new module ``test_shared_rows.py`` 79; ``test_s03_source_checks.py`` 585 -> 600 and ``test_upgrade_local.py``
#    25 -> 36 (the operator step for the rights to advisory locks). Counted by collection (3747 - 3 exclusions).
#    Then from 3744 to 3746 (J-12): ``test_upgrade_local.py`` 36 -> 38 (an old copy is put back). Counted by collection (3749 - 3 exclusions).
#    Then from 3746 to 3751: new module ``test_token_renewal.py`` 5 (the tokens of a long run are renewed). Counted by collection (3754 - 3 exclusions).
# 3. Compensating testcases: S01_COMPENSATING_CASES pins, per test reference, the exact number of PASSED
#    testcases the Q-98 (SRQ-1) compensating control (S01-SEC-79) must have in the run (SR-36). The
#    references parsed from every exclusion's ``compensating_control`` must EQUAL the map's keys (an
#    unparseable, removed or extra reference fails), and each must match exactly its pinned count of
#    PASSED testcases (a removed or an added parametrization fails). Changing the map is a reviewed change;
#    ``tests/gate_exclusions.toml`` is not edited for it (its sha256 is recorded in the gate log).
S01_IGNORED_DIRS: tuple[str, ...] = ("tests/failure_injection", "tests/throwaway")  # run by gate-fi (G4)
S01_REQUIRED_MODULES: tuple[str, ...] = (
    "tests/acceptance/test_auth_and_tenancy.py",
    "tests/acceptance/test_concurrency.py",
    "tests/acceptance/test_error_precedence.py",
    "tests/acceptance/test_goal_create.py",
    "tests/acceptance/test_health_and_seed.py",
    "tests/acceptance/test_idempotency.py",
    "tests/acceptance/test_number_rule.py",
    "tests/acceptance/test_s02_error_precedence.py",
    "tests/acceptance/test_validation.py",
    "tests/ci/test_check_migrations_reviewed.py",
    "tests/ci/test_check_ports.py",
    "tests/ci/test_ci_checks.py",
    "tests/ci/test_ci_test_parts.py",
    "tests/ci/test_demo_s02.py",
    "tests/ci/test_demo_s03.py",
    "tests/ci/test_demo_s04.py",
    "tests/ci/test_fi_stack_refusals.py",
    "tests/ci/test_gate_exclusions.py",
    "tests/ci/test_gate_report.py",
    "tests/ci/test_local_stack_guard.py",
    "tests/ci/test_p18_ci_profile.py",
    "tests/ci/test_records_guard.py",
    "tests/ci/test_s03_replay.py",
    "tests/ci/test_s03_source_checks.py",
    "tests/ci/test_s04_source_checks.py",
    "tests/ci/test_shared_rows.py",
    "tests/ci/test_upgrade_local.py",
    "tests/contract/test_contracts_s01.py",
    "tests/contract/test_contracts_s02.py",
    "tests/contract/test_contracts_s03.py",
    "tests/contract/test_contracts_s04.py",
    "tests/security/test_authn.py",
    "tests/security/test_authz.py",
    "tests/security/test_db_roles.py",
    "tests/security/test_errors.py",
    "tests/security/test_fault_hook.py",
    "tests/security/test_forced_429.py",
    "tests/security/test_health.py",
    "tests/security/test_idempotency.py",
    "tests/security/test_injection.py",
    "tests/security/test_input_limits.py",
    "tests/security/test_inspector_role.py",
    "tests/security/test_internal_error.py",
    "tests/security/test_logging.py",
    "tests/security/test_outbound_disabled.py",
    "tests/security/test_probe_roles.py",
    "tests/security/test_profile_safety.py",
    "tests/security/test_rls.py",
    "tests/security/test_routing.py",
    "tests/security/test_s02_app_role.py",
    "tests/security/test_s02_audit.py",
    "tests/security/test_s02_authz.py",
    "tests/security/test_s02_boot.py",
    "tests/security/test_s02_idempotency.py",
    "tests/security/test_s02_purge.py",
    "tests/security/test_s02_relay_role.py",
    "tests/security/test_s02_tenant.py",
    "tests/security/test_s02_transitions.py",
    "tests/security/test_s03_schema.py",
    "tests/security/test_superuser_guard.py",
    "tests/security/test_tenant.py",
    "tests/security/test_tenant_status.py",
    "tests/security/test_tokens_helper.py",
    "tests/security/test_validation_rules.py",
    "tests/security/unit/test_s02_units.py",
    "tests/security/unit/test_s03_histscan.py",
    "tests/security/unit/test_s04_answers.py",
    "tests/security/unit/test_s04_policy.py",
    "tests/security/unit/test_scratch_identity.py",
    "tests/security/unit/test_token_clock.py",
    "tests/security/unit/test_token_renewal.py",
)
S01_MIN_PASSED = 3751
_EP = "tests/acceptance/test_error_precedence.py"
S01_COMPENSATING_CASES: dict[str, int] = {
    "tests/security/test_input_limits.py::test_limit_counts_bytes_read": 1,
    f"{_EP}::test_row1b_413_streaming": 2,  # [chunked-no-content-length], [chunked-lying-content-length-10]
    f"{_EP}::test_row1_413_beats_415": 1,
    f"{_EP}::test_n2_413_beats_401": 1,
}

# ==== FI completeness floor (SR-105) ==============================================================
# The same for ``make gate-fi``: a dropped module, test or parametrization fails the gate. Changing a value is
# a reviewed change (security reviewer, D-07).
#
# FI_PARTS is the pinned list of required modules AND the exact number of PASSED testcases of each.
# The number is exact, not a minimum: an added testcase fails too, until it is reviewed and both values are
# raised. FI_MIN_PASSED is their sum per part, with no margin. It is written out so that a change of the total shows in
# review; ``test_gate_report.py`` checks that the two agree.
#
# Derivation (2026-12-25), three sources with the same 129 node ids:
#   * ``pytest tests/failure_injection tests/throwaway --collect-only``: 129 collected;
#   * the reviewed green run of ``make gate-fi`` (S02_SECURITY_REVIEW §21.1): ``129 passed``, no skip;
#   * the JUnit of that run: 129 testcases.
# Gate mode allows no skip and this gate has no exclusions, so passed = collected. No parametrization depends on
# the environment (the parameters are literals in the modules), so the count is the same locally and in CI.
# S01 had 9 of these: 5 failure-injection testcases and 4 in ``test_srq3_indirect_superuser.py``, which has 16
# now. S02 adds four modules with 108: 5 + 16 + 108 = 129.
# S02-T14 closes the gaps of the row map with 24 more: processes 29 -> 33, relay_delivery 15 -> 18,
# scratch_cluster 48 -> 65, so 5 + 16 + 132 = 153 (collected; the run on the commit is in the S02 gate record).
# S03: the new module test_s03_schema.py with 39 and one kill point more in relay_crash (16 -> 17): 153 + 40 = 193.
# Then the five modules of the real S03 processes: 12 + 29 + 8 + 16 + 30 = 95, so 193 + 95 = 288.
# S04: test_s03_schema.py 39 -> 43 (two more tables of the monitor, the agent role, the comparison of 0004 and 0005), so base is 197. The S03 modules run with a planner and an
# agent worker: test_s03_kill.py 29 -> 35 (three goals begun under S03, one late attempt and two outages while the agent worker starts), so s03 is 101. The part s04:
# test_s04_budget.py 16, test_s04_call.py 20, test_s04_gateway.py 21, test_s04_goal.py 20, test_s04_money.py 54,
# test_s04_plan_cost.py 35 and test_s04_schema.py 74, so 240; together 538.
# Then the three files that waited for the processes of S04: test_s04_kill.py 19, test_s04_monitor.py 6 and test_s04_processes.py 15; and the
# gaps of the row map: test_s04_budget.py 16 -> 18 (which window is named), test_s04_call.py 20 -> 21 (the isolation of each transaction),
# test_s04_goal.py 20 -> 24 (a slow drip, a silent process, the first rows of a day and a month, a plan step done again),
# test_s04_money.py 54 -> 55 (the last second of the seven days) and test_s04_gateway.py 21 -> 28 (a change after the decision, for both
# tools). So s04 is 295; together 593 (collected).
# Then test_s04_goal.py 24 -> 28 (a call that takes longer than the heartbeat limit, and three with the log records at every level),
# test_s04_call.py 21 -> 22 (the same for one call) and test_s04_plan_cost.py 35 -> 36 (a plan that is looked at again), so s04 is 301; together 599 (collected).
# Then test_s03_kill.py 35 -> 36 (the server loses everything while an event of one goal still waits), so s03 is 102; together 600 (collected).
# SR-153: the new module test_s04_suspension.py with 17 (a customer is suspended while its effects never stop), so s04 is 318; together 617 (collected).
#
# Not detected: one testcase replaced by another in the same module. That stays with the review (as SR-40).
# The gate runs in three parts, each on a throwaway stack of its own and as a hosted job of its own: ``base``, ``s03``
# (the real S03 processes, killed and stopped) and ``s04`` (the model call). A part without a module is red. A module belongs to
# exactly one part.
FI_PARTS: dict[str, dict[str, int]] = {
    "base": {
        "tests/failure_injection/test_atomic_rollback.py": 3,
        "tests/failure_injection/test_db_outage.py": 1,
        "tests/failure_injection/test_restart_persistence.py": 1,
        "tests/failure_injection/test_s02_processes.py": 33,
        "tests/failure_injection/test_s02_relay_crash.py": 17,
        "tests/failure_injection/test_s02_relay_delivery.py": 18,
        "tests/failure_injection/test_s02_scratch_cluster.py": 65,
        "tests/failure_injection/test_s03_schema.py": 43,
        "tests/throwaway/test_srq3_indirect_superuser.py": 16,
    },
    "s03": {
        "tests/failure_injection/test_s03_activities.py": 12,
        "tests/failure_injection/test_s03_kill.py": 36,
        "tests/failure_injection/test_s03_monitor.py": 8,
        "tests/failure_injection/test_s03_processes.py": 16,
        "tests/failure_injection/test_s03_relay.py": 30,
    },
    "s04": {
        "tests/failure_injection/test_s04_budget.py": 18,
        "tests/failure_injection/test_s04_call.py": 22,
        "tests/failure_injection/test_s04_gateway.py": 28,
        "tests/failure_injection/test_s04_goal.py": 28,
        "tests/failure_injection/test_s04_kill.py": 19,
        "tests/failure_injection/test_s04_money.py": 55,
        "tests/failure_injection/test_s04_monitor.py": 6,
        "tests/failure_injection/test_s04_plan_cost.py": 36,
        "tests/failure_injection/test_s04_processes.py": 15,
        "tests/failure_injection/test_s04_schema.py": 74,
        "tests/failure_injection/test_s04_suspension.py": 17,
    },
}
FI_MIN_PASSED: dict[str, int] = {"base": 197, "s03": 102, "s04": 318}  # together 617

# A test node named in an exclusion's ``compensating_control`` (SR-30): ``tests/<path>.py::name`` (a class
# path ``::Class::name`` and a ``[param]`` suffix are allowed), a bare module ``tests/<path>.py`` (all of
# its testcases), or the shorthand ``::name``, which belongs to the module named last before it.
_NODE_NAME = r"::[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*(?:\[[^\]\s]*\])?"
NODE_REF_RE = re.compile(
    rf"(?<![\w/.-])(?P<file>tests/[\w/.-]+?\.py)(?:(?P<sel>{_NODE_NAME})|(?![\w/-]|\.\w))"  # module[::name]
    rf"|(?<![\w:])(?P<bare>{_NODE_NAME})"  # ::name shorthand
)


def s01_required_modules(repo: Path = REPO) -> list[str]:
    """S01_REQUIRED_MODULES plus every ``test_*.py`` / ``*_test.py`` under ``tests/`` outside
    S01_IGNORED_DIRS (hidden directories such as ``tests/.venv`` and ``__pycache__`` are not test code)."""
    found = set(S01_REQUIRED_MODULES)
    for p in [*(repo / "tests").rglob("test_*.py"), *(repo / "tests").rglob("*_test.py")]:
        rel = p.relative_to(repo)
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            continue
        posix = rel.as_posix()
        if any(posix.startswith(d + "/") for d in S01_IGNORED_DIRS):
            continue
        found.add(posix)
    return sorted(found)


def parse_node_refs(text: str) -> list[str]:
    """The test node references in a ``compensating_control`` text, in order, shorthand resolved.

    Raises ``ValueError`` if a ``::name`` shorthand has no preceding module, or if the text names no test
    at all (a compensating control that names no test cannot be bound to the run)."""
    refs: list[str] = []
    current: str | None = None
    for m in NODE_REF_RE.finditer(text):
        if m.group("file"):
            current = m.group("file")
            refs.append(current + (m.group("sel") or ""))
        else:
            if current is None:
                raise ValueError(f"compensating_control: {m.group('bare')!r} has no preceding tests/....py module")
            refs.append(current + m.group("bare"))
    if not refs:
        raise ValueError("compensating_control names no test node (tests/<module>.py::<test>); it cannot be verified")
    return list(dict.fromkeys(refs))


def _ref_matches(ref: str, nodeid: str) -> bool:
    """``ref`` names ``nodeid``: a bare module names all its testcases; a function names all its
    parametrizations; a ref with ``[param]`` names exactly that testcase."""
    if "::" not in ref:
        return nodeid.startswith(ref + "::")
    if "[" in ref:
        return nodeid == ref
    return nodeid == ref or nodeid.startswith(ref + "[")


@dataclass
class Case:
    nodeid: str
    outcome: str  # passed | skipped | failure | error | multiple
    message: str = ""


@dataclass
class Result:
    problems: list[str] = field(default_factory=list)
    passed: int = 0
    excluded: list[tuple[str, str]] = field(default_factory=list)  # (id, junit message)
    compensating: dict[str, list[str]] = field(default_factory=dict)  # ref -> PASSED nodeids (SR-30)
    required_modules: int = 0

    def fail(self, msg: str) -> None:
        self.problems.append(msg)


def _nodeid(classname: str, name: str) -> str:
    """pytest xunit2: classname = dotted module path (+ ``.Class``), name = function[param]."""
    parts = classname.split(".")
    # A class segment starts with an upper-case letter by pytest convention (Test*); the suite uses none,
    # but keep it correct: module path = the leading lower-case segments.
    mod = [p for p in parts if not p[:1].isupper()]
    cls = [p for p in parts if p[:1].isupper()]
    return "/".join(mod) + ".py::" + "::".join([*cls, name])


def read_junit(path: Path) -> tuple[dict[str, int], list[Case]]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    cases: list[Case] = []
    for s in suites:
        for k in totals:
            totals[k] += int(s.get(k, "0"))
        for tc in s.iter("testcase"):
            nid = _nodeid(tc.get("classname", ""), tc.get("name", ""))
            kids = [c for c in tc if c.tag in ("failure", "error", "skipped")]
            if not kids:
                cases.append(Case(nid, "passed"))
            elif len(kids) > 1:
                cases.append(Case(nid, "multiple", "; ".join(f"{c.tag}: {c.get('message', '')}" for c in kids)))
            else:
                k = kids[0]
                cases.append(Case(nid, "failure" if k.tag == "failure" else k.tag, k.get("message", "")))
    return totals, cases


def final_summary(log_text: str) -> str | None:
    """The last pytest summary body, with a trailing ``N warning(s)`` part removed (warnings are reported
    by pytest but are not an outcome; every outcome word stays and is compared exactly)."""
    found = [m.group("body") for ln in log_text.splitlines() if (m := SUMMARY_RE.match(ln.strip()))]
    if not found:
        return None
    return ", ".join(p for p in found[-1].split(", ") if not re.fullmatch(r"\d+ warnings?", p))


def check_s01(junit: Path, log: Path, excl: ExclusionSet) -> Result:
    res = Result()
    totals, cases = read_junit(junit)
    wanted = excl.by_id()
    by_id: dict[str, list[Case]] = {}
    for c in cases:
        by_id.setdefault(c.nodeid, []).append(c)
    if totals["failures"] or totals["errors"]:
        res.fail(f"JUnit: failures={totals['failures']} errors={totals['errors']} (must be 0)")
    if totals["skipped"] != len(wanted):
        res.fail(f"JUnit: skipped={totals['skipped']}, expected exactly {len(wanted)} (the EXCLUDED ids)")
    for eid, entry in wanted.items():
        got = by_id.get(eid, [])
        if len(got) != 1:
            res.fail(f"JUnit: exclusion id {eid} appears {len(got)} time(s), expected exactly once")
            continue
        c = got[0]
        if c.outcome == "passed":
            res.fail(f"JUnit: exclusion id {eid} is recorded as PASSED; a named exclusion is never passed")
            continue
        if c.outcome != "skipped":
            res.fail(f"JUnit: exclusion id {eid} is recorded as {c.outcome} ({c.message[:200]!r}), not EXCLUDED")
            continue
        row_id = entry.row.split()[0]
        if not c.message.startswith(f"EXCLUDED ({row_id}, ") or not c.message.endswith(f"BLOCKED: {entry.blocked_reason}"):
            res.fail(f"JUnit: exclusion id {eid} is skipped with message {c.message[:200]!r}; expected "
                     f"'EXCLUDED ({row_id}, ...): BLOCKED: {entry.blocked_reason}'")
            continue
        res.excluded.append((eid, c.message))
    for c in cases:
        if c.nodeid in wanted:
            continue
        if c.outcome == "passed":
            res.passed += 1
        elif c.outcome == "skipped":
            res.fail(f"JUnit: {c.nodeid} is skipped ({c.message[:200]!r}) but is not a named exclusion "
                     "(a gate-mode skip is a failure, SR-06)")
        else:
            res.fail(f"JUnit: {c.nodeid} {c.outcome}: {c.message[:200]!r}")
    for nid, got in by_id.items():
        if nid not in wanted and len(got) > 1:  # pytest de-duplicates node ids; a duplicate is tampering (SR-37)
            res.fail(f"JUnit: testcase {nid} appears {len(got)} times, expected once (duplicates never count)")
    if res.passed == 0:
        res.fail("JUnit: 0 passed testcases (a gate run must not pass vacuously)")
    _check_compensating(res, cases, excl)
    _check_floor(res, cases)

    text = log.read_text(errors="replace")
    body = final_summary(text)
    expect = f"{res.passed} passed, {len(wanted)} excluded"
    if body is None:
        res.fail("log: no pytest summary line found")
    elif body != expect:
        res.fail(f"log: summary is {body!r}, expected exactly {expect!r} (0 failed, 0 errors, 0 skipped)")
    counts = [int(m.group(1)) for ln in text.splitlines() if (m := EXCLUDED_COUNT_RE.match(ln.strip()))]
    listed = [m.group(1) for ln in text.splitlines() if (m := EXCLUDED_ID_RE.match(ln.strip()))]
    if counts != [len(wanted)]:
        res.fail(f"log: 'EXCLUDED: N' line(s) {counts}, expected exactly [{len(wanted)}]")
    if sorted(listed) != sorted(wanted):
        res.fail(f"log: EXCLUDED section lists {sorted(listed)}, expected exactly {sorted(wanted)}")
    if f"sha256={excl.sha256}" not in text:
        res.fail(f"log: the gate-exclusions section does not name the exclusion file's sha256 {excl.sha256}")
    return res


def _check_compensating(res: Result, cases: list[Case], excl: ExclusionSet) -> None:
    """SR-30 / SR-36: the test references parsed from each exclusion's ``compensating_control`` equal the
    keys of S01_COMPENSATING_CASES, and each reference matches exactly its pinned number of testcases in
    this JUnit, all PASSED. Anything else (unparseable, removed or extra reference; missing, skipped, failed,
    errored, removed or added testcase) -> the run is not a clean gate result, naming the reference."""
    excluded_ids = set(excl.by_id())
    pinned = S01_COMPENSATING_CASES
    checked: dict[str, bool] = {}  # ref -> verified (each ref is checked against the JUnit once)
    for e in excl.entries:
        try:
            refs = parse_node_refs(e.compensating_control)
        except ValueError as exc:
            res.fail(f"exclusion {e.id}: {exc}")
            refs = []
        for ref in refs:
            if ref not in pinned:
                res.fail(f"compensating control of {e.id}: reference {ref} is not in S01_COMPENSATING_CASES (the "
                         "pinned compensating testcases; change the map only in review)")
        for ref in pinned:
            if ref not in refs:
                res.fail(f"compensating control of {e.id}: pinned reference {ref} is not named by the "
                         "compensating_control text (removed, or not parseable as tests/<module>.py::<test>)")
        for ref in refs:
            if ref in checked:
                continue
            checked[ref] = False
            hits = [c for c in cases if _ref_matches(ref, c.nodeid)]
            if any(c.nodeid in excluded_ids for c in hits):
                res.fail(f"compensating control: {ref} names an EXCLUDED test; an exclusion cannot compensate "
                         "for itself")
                continue
            if not hits:
                res.fail(f"compensating control: test {ref} is MISSING from the JUnit (it did not run); the "
                         "exclusion is only valid in a run where its compensating control passed")
                continue
            bad = [c for c in hits if c.outcome != "passed"]
            for c in bad:
                res.fail(f"compensating control: test {c.nodeid} is {c.outcome.upper()}, not PASSED "
                         f"({c.message[:200]!r})")
            if ref in pinned and len(hits) != pinned[ref]:
                res.fail(f"compensating control: test {ref} has {len(hits)} testcase(s) in the JUnit, expected "
                         f"exactly {pinned[ref]} (S01_COMPENSATING_CASES): "
                         f"{', '.join(c.nodeid.split('::', 1)[1] for c in hits)}")
                continue
            if not bad and ref in pinned:
                checked[ref] = True
                res.compensating[ref] = [c.nodeid for c in hits]


def _check_floor(res: Result, cases: list[Case]) -> None:
    """SR-30 completeness floor (S01_REQUIRED_MODULES / S01_MIN_PASSED, defined once at the top)."""
    passed_modules = {c.nodeid.split("::", 1)[0] for c in cases if c.outcome == "passed"}
    required = s01_required_modules()
    res.required_modules = len(required)
    for m in required:
        if m not in passed_modules:
            res.fail(f"floor: required module {m} has no PASSED testcase in the JUnit (dropped, ignored, renamed "
                     "or deleted; change S01_REQUIRED_MODULES only in review)")
    if res.passed < S01_MIN_PASSED:
        res.fail(f"floor: {res.passed} passed < S01_MIN_PASSED {S01_MIN_PASSED} (tests disappeared since the "
                 "reviewed run; lower the floor only in review)")


def _check_fi_floor(res: Result, cases: list[Case], part: str) -> None:
    """SR-105 completeness floor (FI_PARTS / FI_MIN_PASSED, defined once at the top)."""
    pinned, floor = FI_PARTS[part], FI_MIN_PASSED[part]
    if not pinned:
        res.fail(f"floor: part {part} of FI_PARTS names no module, so nothing was tested")
    ids = Counter(c.nodeid for c in cases)
    for nid, n in ids.items():
        if n > 1:
            res.fail(f"JUnit: testcase {nid} appears {n} times, expected once (duplicates never count)")
    passed = Counter(c.nodeid.split("::", 1)[0] for c in cases if c.outcome == "passed")
    res.required_modules = len(pinned)
    for m, want in pinned.items():
        if passed[m] != want:
            res.fail(f"floor: module {m} has {passed[m]} PASSED testcase(s), expected exactly {want} "
                     "(FI_PARTS; change it only in review)")
    for m in sorted({nid.split("::", 1)[0] for nid in ids} - set(pinned)):
        res.fail(f"floor: module {m} is not in part {part} of FI_PARTS (a new module is added there in review)")
    for m in fi_modules_on_disk():
        if (parts := sum(m in p for p in FI_PARTS.values())) != 1:
            res.fail(f"module {m} is in no part of FI_PARTS, so no gate runs it" if parts == 0 else
                     f"module {m} is in more than one part of FI_PARTS, so its testcases would count {parts} times")
    if res.passed < floor:
        res.fail(f"floor: {res.passed} passed < FI_MIN_PASSED {floor} (tests disappeared since the "
                 "reviewed run; lower the floor only in review)")


def fi_modules_on_disk() -> list[str]:
    return sorted(p.relative_to(REPO).as_posix() for d in S01_IGNORED_DIRS for pat in ("test_*.py", "*_test.py")
                  for p in (REPO / d).rglob(pat))


def check_fi(junit: Path, log: Path, part: str) -> Result:
    res = Result()
    totals, cases = read_junit(junit)
    if totals["failures"] or totals["errors"] or totals["skipped"]:
        res.fail(f"JUnit: failures={totals['failures']} errors={totals['errors']} skipped={totals['skipped']} (all must be 0)")
    for c in cases:
        if c.outcome == "passed":
            res.passed += 1
        else:
            res.fail(f"JUnit: {c.nodeid} {c.outcome}: {c.message[:200]!r}")
    _check_fi_floor(res, cases, part)
    body = final_summary(log.read_text(errors="replace"))
    expect = f"{res.passed} passed"
    if body is None:
        res.fail("log: no pytest summary line found")
    elif body != expect:
        res.fail(f"log: summary is {body!r}, expected exactly {expect!r}")
    return res


def pending_tests(repo: Path) -> list[str]:
    return sorted(p.relative_to(repo).as_posix() for p in (repo / "tests").rglob("pending_*.py") if ".venv" not in p.parts)


def pending_problems(repo: Path) -> list[str]:
    """A gate record may not stand beside tests of its stage that were never run."""
    recorded = [int(m["number"]) for p in (repo / "docs" / "evidence").glob("*")
                if (m := GATE_RECORD_RE.match(p.name.lower())) and m["kind"] == "s"]
    out = []
    for f in pending_tests(repo):
        m = re.match(r"pending_s(\d+)_", f.rsplit("/", 1)[1])
        if not m:
            out.append(f"{f}: the name must be pending_sNN_*.py, with the stage")
        elif max(recorded, default=0) >= int(m[1]):
            out.append(f"{f} was never run, and docs/evidence has the gate record of stage {max(recorded)}")
    return out


def compensating_file_checksums(excl: ExclusionSet) -> list[str]:
    """SR-40 (S01-ratified §8.8): sha256 of every file holding a compensating test, next to the exclusion
    file's sha256, so the gate record pins the exact compensating code that ran."""
    root = Path(__file__).resolve().parents[2]  # repository root (tests/ci/ -> tests/ -> root)
    files = sorted({ref.split("::", 1)[0] for e in excl.by_id().values()
                    for ref in parse_node_refs(e.compensating_control)})
    return [f"compensating file: {f} sha256={hashlib.sha256((root / f).read_bytes()).hexdigest()}"
            for f in files]


def report_text(res: Result, excl: ExclusionSet) -> str:
    entries = excl.by_id()
    lines = [
        "gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5): EXCLUDED, never passed",
        f"file: {excl.path} sha256={excl.sha256}",
        *compensating_file_checksums(excl),
        f"passed: {res.passed}   EXCLUDED: {len(res.excluded)}   failed: 0   errors: 0   skipped (non-excluded): 0",
        f"floor (SR-30): passed {res.passed} >= S01_MIN_PASSED {S01_MIN_PASSED}; "
        f"{res.required_modules} required module(s), each with >= 1 PASSED testcase",
    ]
    for eid, msg in res.excluded:
        e = entries[eid]
        lines += [
            f"EXCLUDED {eid}",
            f"    row: {e.row}",
            f"    ruling: {e.ruling}",
            f"    compensating control: {e.compensating_control}",
            *(f"    compensating test verified PASSED: {ref} ({len(res.compensating[ref])} testcase(s): "
              f"{', '.join(n.split('::', 1)[1] for n in res.compensating[ref])})"
              for ref in parse_node_refs(e.compensating_control)),
            f"    expires: {e.expires}",
            f"    junit: <skipped message={msg!r}>",
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("mode", choices=("s01", "fi", "fi-modules"))
    ap.add_argument("--junit", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--exclusions", type=Path, default=REPO / "tests" / "gate_exclusions.toml")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--part", choices=sorted(FI_PARTS))
    args = ap.parse_args(argv)
    if (args.mode == "s01") != (args.part is None):
        ap.error("--part belongs to fi and fi-modules, and they need it")
    if args.mode == "fi-modules":
        if not FI_PARTS[args.part]:
            print(f"check-gate-report: FAIL: part {args.part} of FI_PARTS names no module, so nothing would be tested", file=sys.stderr)
            return 1
        print("\n".join(FI_PARTS[args.part]))
        return 0
    if args.junit is None or args.log is None:
        ap.error(f"{args.mode} needs --junit and --log")
    try:
        if args.mode == "s01":
            excl = parse_exclusions(args.exclusions)
            res = check_s01(args.junit, args.log, excl)
        else:
            excl = None
            res = check_fi(args.junit, args.log, args.part)
    except (OSError, ET.ParseError, ExclusionError, ValueError) as exc:
        print(f"check-gate-report: unreadable input: {exc}", file=sys.stderr)
        return 2
    for f in pending_tests(REPO):
        print(f"check-gate-report: NOT RUN: {f} (tests written before their product code; they count for nothing)")
    for p in pending_problems(REPO):
        res.fail(f"pending tests: {p}")
    if res.problems:
        for p in res.problems:
            print(f"check-gate-report: FAIL: {p}", file=sys.stderr)
        print(f"check-gate-report [{args.mode}]: NOT a clean gate result ({len(res.problems)} problem(s))", file=sys.stderr)
        return 1
    if excl is not None:
        text = report_text(res, excl)
        print(text, end="")
        if args.report:
            args.report.write_text(text)
        ncases = len({n for ns in res.compensating.values() for n in ns})
        print(f"check-gate-report [s01]: OK: {res.passed} passed, {len(res.excluded)} EXCLUDED (exactly the "
              f"{len(res.excluded)} ids of {args.exclusions}), 0 failed, 0 errors, 0 skipped; compensating "
              f"control verified: {len(res.compensating)} named test(s), {ncases} testcase(s) PASSED; floor: "
              f"{res.passed} >= {S01_MIN_PASSED} passed, {res.required_modules} required modules each passed")
    else:
        print(f"check-gate-report [fi {args.part}]: OK: {res.passed} passed, 0 failed, 0 errors, 0 skipped, 0 excluded; "
              f"floor: {res.passed} >= {FI_MIN_PASSED[args.part]} passed, {res.required_modules} modules each with its pinned count")
    return 0


if __name__ == "__main__":
    sys.exit(main())
