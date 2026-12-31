"""Fixtures of the modules that run the real processes: S02 (``security/_relay.py``), S03 (``security/_s03.py``)
and S04 (``security/_s04_stage.py``)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from security._relay import Bench
from security._s04_stage import AgentStage
from security._scratch import Scratch, scratch_cluster
from security._temporal import Temporal


@pytest.fixture(scope="module")
def relay_cluster() -> Iterator[Scratch]:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def relay_template(relay_cluster) -> str:
    """The newest schema with every operator step and two tenants, no goal and no event."""
    return relay_cluster.new().make_empty_head().name


@pytest.fixture(scope="module")
def temporal(relay_cluster) -> Temporal:
    """The Temporal dev server of the cluster (S03): one for the module, its workflows are per goal."""
    return Temporal(relay_cluster)


@pytest.fixture
def bench(relay_cluster, relay_template, temporal) -> Bench:
    """A database of its own for this test."""
    return Bench(relay_cluster, relay_template, temporal)


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    """As ``bench``, with the processes of S03 and the agent worker. The end of the test stops them, then scans every history and every output."""
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()
