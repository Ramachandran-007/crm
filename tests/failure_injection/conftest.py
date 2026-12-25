"""Fixtures of the S02 modules that run the relay and purge commands (``security/_relay.py``)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from security._relay import Bench
from security._scratch import Scratch, scratch_cluster


@pytest.fixture(scope="module")
def relay_cluster() -> Iterator[Scratch]:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def relay_template(relay_cluster) -> str:
    """Schema 0003 with both operator steps and two tenants, no goal and no event."""
    return relay_cluster.new().make_empty_s02().name


@pytest.fixture
def bench(relay_cluster, relay_template) -> Bench:
    """A database of its own for this test."""
    return Bench(relay_cluster, relay_template)
