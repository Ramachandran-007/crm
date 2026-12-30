"""Readiness checks the schema revision (S03_WORKFLOW_DESIGN.md §7, OD-6, Q-172), against PostgreSQL."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from pg_testkit import Api, err
from sqlalchemy import text


@pytest.fixture
def owner(api: Api) -> Iterator[object]:
    """Run SQL as the owner; revision and grant are put back afterwards."""

    def run(*statements: str) -> None:
        with api.db.engine.begin() as c:
            for s in statements:
                c.execute(text(s))

    logger = logging.getLogger("revenueos_api")
    if api.logs not in logger.handlers:  # a unit test that ran in between has set up logging anew
        logger.addHandler(api.logs)
        logger.setLevel("INFO")
    with api.db.engine.connect() as c:
        (revision,) = c.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    assert revision == "0005"  # the schema under test
    try:
        yield run
    finally:
        run("DELETE FROM alembic_version",
            "GRANT SELECT ON alembic_version TO revenueos_app",
            f"INSERT INTO alembic_version (version_num) VALUES ('{revision}')")  # fmt: skip


SET = "UPDATE alembic_version SET version_num = '{}'"


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        (SET.format("0003_s02_events"), "schema_revision"),  # the API is deployed before the migration
        (SET.format("0006"), "schema_revision"),  # a schema this code does not know
        (SET.format("0004x"), "schema_revision"),
        (SET.format("0005x"), "schema_revision"),
        (SET.format(""), "schema_revision"),
        ("DELETE FROM alembic_version", "schema_revision"),
        ("INSERT INTO alembic_version (version_num) VALUES ('0003_s02_events')", "schema_revision"),  # two heads
        ("REVOKE SELECT ON alembic_version FROM revenueos_app", "schema_unreadable"),
    ],
    ids=["older", "newer", "similar to 0004", "similar to 0005", "blank", "none", "two", "no right to read it"],
)
def test_another_schema_revision_is_not_ready(api: Api, owner, sql: str, reason: str) -> None:
    assert api.http.get("/health/ready").status_code == 200
    owner(sql)
    r = api.http.get("/health/ready")
    data = err(r, 503, "dependency_unavailable")
    assert "retry-after" in r.headers
    told = r.text.replace(data["request_id"], "")  # random hex digits, which can contain "0005"
    assert not any(word in told for word in ("0003", "0004", "0005", "0006", "alembic", "schema"))
    assert api.logs.of_request(data["request_id"])["reason"] == f"not_ready:{reason}"
    assert api.http.get("/health/live").status_code == 200  # alive, only not ready


def test_ready_again_after_the_migration(api: Api, owner) -> None:
    owner(SET.format("0003_s02_events"))
    assert api.http.get("/health/ready").status_code == 503
    for revision in ("0004", "0005"):  # before and after migration 0005
        owner(SET.format(revision))
        assert api.http.get("/health/ready").json() == {"status": "ready"}, revision
