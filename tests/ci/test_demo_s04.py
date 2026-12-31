"""The S04 demo script when things go wrong around it: every case of ``test_demo_s02.py`` on ``infra/local/demo-s04.sh``, and midnight."""

from __future__ import annotations

from pathlib import Path

import pytest

from test_demo_s02 import (  # noqa: F401 - pytest collects the imported cases here, with this module's ``demo``
    _run,
    folder,
    test_docker_not_usable_names_the_case_and_what_to_do,
    test_kill_9_of_the_outer_process_stops_the_demo_and_removes_its_stack,
    test_sr125_nothing_of_dockers_own_text_is_printed,
    test_the_next_start_leaves_a_stack_alone_that_may_be_someone_elses,
    test_the_next_start_removes_what_is_provably_its_own_and_says_so,
)

pytestmark = [pytest.mark.ci_check, pytest.mark.security]


@pytest.fixture
def demo() -> str:
    return "demo-s04"


@pytest.mark.parametrize(("india", "starts"), [("2349", True), ("2350", False), ("2359", False), ("0000", True), ("0809", True)])
def test_it_does_not_start_when_the_day_of_the_money_is_about_to_end(folder: Path, india: str, starts: bool) -> None:  # noqa: F811
    """The counter of the day begins anew at midnight in India (S01-ratified, Q-13). A demo that ran over it would count wrong."""
    code, out = _run(folder, QA_INDIA=india)
    log = (folder / "state" / "log").read_text(encoding="utf-8")
    assert (" up " in log) == starts, log
    if starts:
        assert code == 1 and "[FAILED] blank PostgreSQL started" in out, out  # the stand-in cannot start one
    else:
        assert code == 2 and "prerequisite missing: it is almost midnight in India" in out, out
