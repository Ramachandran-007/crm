"""The S03 demo script when things go wrong around it: every case of ``test_demo_s02.py`` on ``infra/local/demo-s03.sh``."""

from __future__ import annotations

import pytest

from test_demo_s02 import (  # noqa: F401 - pytest collects the imported cases here, with this module's ``demo``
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
    return "demo-s03"
