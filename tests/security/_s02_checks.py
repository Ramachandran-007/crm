"""Database checks of the S02 role rows that are also run against a MUTATED schema (QA-owned).

Each function raises ``AssertionError`` when the property does not hold. ``test_s02_relay_role.py`` and
``test_s02_purge.py`` run them on the real schema and must pass; ``tests/failure_injection/
test_s02_scratch_cluster.py`` runs the SAME functions on a throwaway database from which one control was removed
and must see them fail. So a check that cannot detect the hole is found (rows marked MUT, list section 7 rule 6).
Every transaction here is rolled back.
"""

from __future__ import annotations

import uuid
from typing import Any

from ._db import run
from ._s02 import rolled_back

CONSUMER = "delivery_probe"  # the one consumer of S02 (DB design section 2.2)
DENIED, CHECK, FOREIGN_KEY = "42501", "23514", "23503"
PUBLISH = (
    "UPDATE outbox_events SET published_at = now(), delivered_by = %(consumer)s, claim_token = NULL, "
    "claimed_until = NULL WHERE id = %(id)s"
)
QUARANTINE = (
    "UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected', claim_token = NULL, "
    "claimed_until = NULL WHERE id = %(id)s"
)


def expect(out, *, sqlstate: str | None = None, rowcount: int | None = None, what: str = "") -> None:
    assert out.sqlstate == sqlstate, f"{what}: sqlstate {out.sqlstate} rowcount={out.rowcount} {out.message!r}, expected {sqlstate}"
    if rowcount is not None:
        assert out.rowcount == rowcount, f"{what}: rowcount {out.rowcount}, expected {rowcount}"


def published_row_is_out_of_reach(relay, event: uuid.UUID, tenant: Any) -> None:
    """S02-SEC-04 (N-06): a published row is neither visible nor changeable, without and with its context."""
    for context in (None, tenant):
        with rolled_back(relay, context):
            seen = run(relay, "SELECT id FROM outbox_events WHERE id = %s", (event,))
            assert seen.ok and seen.rows == [], f"published row visible to the relay (context {context})"
        with rolled_back(relay, context):
            out = run(relay, "UPDATE outbox_events SET published_at = NULL, delivered_by = NULL WHERE id = %s", (event,))
            expect(out, rowcount=0, what=f"un-publish (context {context})")


def quarantined_row_is_frozen(relay, event: uuid.UUID, tenant: Any) -> None:
    """S02-SEC-05 (N-43, D-49): once quarantined, a row stays visible and cannot be released, published,
    reset or re-labelled. The quarantine is made inside the rolled-back transaction."""
    changes = {
        "release": "UPDATE outbox_events SET quarantined_at = NULL, quarantine_reason = NULL WHERE id = %(id)s",
        "release and publish": (
            "UPDATE outbox_events SET quarantined_at = NULL, quarantine_reason = NULL, published_at = now(), "
            "delivered_by = %(consumer)s WHERE id = %(id)s"
        ),
        "reset attempts": "UPDATE outbox_events SET attempts = 0 WHERE id = %(id)s",
        "change reason": "UPDATE outbox_events SET quarantine_reason = 'attempts_exhausted' WHERE id = %(id)s",
    }
    for context in (None, tenant):
        for what, statement in changes.items():
            with rolled_back(relay, context):
                p = {"id": event, "consumer": CONSUMER}
                expect(run(relay, QUARANTINE, p), rowcount=1, what="setup: quarantine a waiting row")
                expect(run(relay, statement, p), rowcount=0, what=f"{what} (context {context})")
                still = run(relay, "SELECT quarantined_at IS NOT NULL FROM outbox_events WHERE id = %(id)s", p)
                assert still.ok and still.rows == [(True,)], f"{what}: quarantined row not visible any more: {still}"


def cannot_publish_without_receipt(relay, event: uuid.UUID, other_event: uuid.UUID, tenant: Any, other_tenant: Any) -> None:
    """S02-SEC-06 (N-42 a-c, SR-84): neither event has an inbox row. No receipt: 23514; an invented one: 23503."""
    for context in (None, tenant, other_tenant):
        for ev in (event, other_event):
            p = {"id": ev, "consumer": CONSUMER}
            with rolled_back(relay, context):
                out = run(relay, "UPDATE outbox_events SET published_at = now() WHERE id = %(id)s", p)
                expect(out, sqlstate=CHECK, what="publish without a receipt")
                assert out.detail == "", f"the CHECK error shows row data: {out.detail!r}"
            with rolled_back(relay, context):
                out = run(relay, "UPDATE outbox_events SET delivered_by = %(consumer)s WHERE id = %(id)s", p)
                expect(out, sqlstate=CHECK, what="receipt on a row that stays unpublished")
            for consumer in (CONSUMER, "no_such_consumer", "sec_probe"):
                with rolled_back(relay, context):
                    out = run(relay, PUBLISH, {"id": ev, "consumer": consumer})
                    expect(out, sqlstate=FOREIGN_KEY, what=f"receipt {consumer!r} without an inbox row")
                    assert str(ev) not in out.detail + out.message, "the 23503 text shows key values"
            for wrong_case in ("Delivery_Probe", "DELIVERY_PROBE"):
                with rolled_back(relay, context):
                    out = run(relay, PUBLISH, {"id": ev, "consumer": wrong_case})
                    expect(out, sqlstate=FOREIGN_KEY, what=f"receipt {wrong_case!r}")


def purge_reaches_expired_rows_only(purge, inspector_count, tenant: Any) -> None:
    """S02-SEC-11 (N-13, N-14, D-37): without a WHERE, the DELETE removes exactly the expired rows, in every
    context. ``inspector_count()`` gives (expired, live) over all tenants. Rolled back: nothing is lost."""
    expired, live = inspector_count()
    assert expired >= 2 and live >= 2, f"vacuous: {expired} expired and {live} live keys"
    for context in (None, tenant):
        with rolled_back(purge, context):
            expect(run(purge, "DELETE FROM goal_requests"), rowcount=expired, what=f"purge (context {context})")
