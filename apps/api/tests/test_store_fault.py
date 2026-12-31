"""SR-05 at the store layer: the FI-001 fault point raises INSIDE the goal transaction, so the
transaction rolls back (nothing committed) and the error is a ``DependencyUnavailable`` (-> 503).

Unit layer with a recording fake for ``tenant_transaction`` (no PostgreSQL). The live rollback is
QA's FI-001/FI-002 (e2e) and is not claimed here.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

import revenueos_api.store as store_mod
from revenueos_api.store import Created, DependencyUnavailable, GoalStore
from revenueos_api.tokens import Principal
from revenueos_contracts import GoalCreateV1

TENANT = uuid.UUID("019b1a00-5eed-7000-8000-00000000000a")


class _Result:
    def __init__(self, value: Any) -> None:
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value


class _Conn:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def execute(self, statement: Any, _params: Any = None) -> _Result:
        sql = " ".join(str(statement).split())
        table = next(t for t in ("tenants", "goal_requests", "goals", "domain_events", "outbox_events") if f" {t} " in f" {sql} ")
        self.log.append(f"{sql.split()[0].lower()}:{table}")
        return _Result("active" if table == "tenants" else uuid.uuid4())


@pytest.fixture
def tx_log(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    log: list[str] = []

    @contextmanager
    def fake_tenant_transaction(_engine: Any, tenant_id: uuid.UUID) -> Iterator[_Conn]:
        assert tenant_id == TENANT
        log.append("begin")
        try:
            yield _Conn(log)
        except BaseException:
            log.append("rollback")
            raise
        log.append("commit")

    monkeypatch.setattr(store_mod, "tenant_transaction", fake_tenant_transaction)
    return log


def _goal() -> GoalCreateV1:
    return GoalCreateV1.model_validate(
        {
            "intent": "Synthetic research goal (unit)",
            "goal_type": "research_accounts",
            "industry_pack": "b2b_technology_services@0.1.0",
            "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
            "success": {"qualified_accounts": 30, "verified_meetings": 5},
            "execution": {
                "outbound_enabled": False,
                "max_research_sources": 100,
                "max_model_spend_minor": 20000,
                "currency": "INR",
                "deadline": (datetime.now(UTC) + timedelta(days=30)).replace(microsecond=0).isoformat(),
            },
        }
    )


def _create(store: GoalStore) -> Any:
    return store.create_goal(
        principal=Principal(sub="unit-principal-a1", tenant_id=TENANT, roles=frozenset({"business_owner"})),
        idempotency_key="unit-key-sr05",
        fingerprint="0" * 64,
        goal=_goal(),
        request_id="req-" + "0" * 32,
        correlation_id=uuid.uuid4(),
    )


def test_injected_fault_rolls_back_before_the_outbox_insert(tx_log: list[str], monkeypatch) -> None:
    from revenueos_api.fault_inject import INJECTED_DB_FAULT_REASON, InjectedFault, build_fault_hook

    monkeypatch.setenv("REVENUEOS_ENV", "test")
    store = GoalStore(engine=object(), fault_hook=build_fault_hook("after_goal_insert"))  # type: ignore[arg-type]
    with pytest.raises(DependencyUnavailable) as info:
        _create(store)
    assert isinstance(info.value, InjectedFault) and info.value.reason == INJECTED_DB_FAULT_REASON
    assert tx_log == ["begin", "select:tenants", "insert:goal_requests", "insert:goals", "rollback"]
    assert "commit" not in tx_log and "insert:outbox_events" not in tx_log
    assert "insert:domain_events" not in tx_log  # S02: the ledger row is an event write too


def test_without_fault_the_same_transaction_commits_all_four(tx_log: list[str]) -> None:
    out = _create(GoalStore(engine=object()))  # type: ignore[arg-type]
    assert isinstance(out, Created)
    # S02 (D-51): the ledger row comes first, then the delivery row, in the same transaction.
    assert tx_log == ["begin", "select:tenants", "insert:goal_requests", "insert:goals",
                      "insert:domain_events", "insert:outbox_events", "commit"]


@pytest.mark.parametrize("point", ["rate_limited", "spend_cap_reached"])
def test_forced_limit_points_do_not_fault_the_transaction(tx_log: list[str], monkeypatch, point: str) -> None:
    from revenueos_api.fault_inject import build_fault_hook

    monkeypatch.setenv("REVENUEOS_ENV", "test")
    assert isinstance(_create(GoalStore(engine=object(), fault_hook=build_fault_hook(point))), Created)  # type: ignore[arg-type]
    assert tx_log[-1] == "commit"


@pytest.mark.parametrize(("roles", "stored"), [
    ({"business_owner", "superadmin"}, ["business_owner"]), ({"superadmin"}, []), (set(), []),
])
def test_requested_roles_is_always_a_list(monkeypatch: pytest.MonkeyPatch, roles: set[str], stored: list[str]) -> None:
    """S04: empty means "no role, nothing allowed"; NULL would mean "from before S04". The route lets neither
    of the last two through (403), so this is the store alone."""
    rows: list[dict[str, Any]] = []

    class Recording(_Conn):
        def execute(self, statement: Any, params: Any = None) -> _Result:
            if statement is store_mod._INSERT_GOAL_SQL:
                rows.append(params)
            return super().execute(statement, params)

    @contextmanager
    def transaction(_engine: Any, _tenant: uuid.UUID) -> Iterator[_Conn]:
        yield Recording([])

    monkeypatch.setattr(store_mod, "tenant_transaction", transaction)
    GoalStore(engine=object()).create_goal(  # type: ignore[arg-type]
        principal=Principal(sub="unit-principal-a1", tenant_id=TENANT, roles=frozenset(roles)),
        idempotency_key="unit-key-roles", fingerprint="0" * 64, goal=_goal(), request_id="req-" + "0" * 32,
        correlation_id=uuid.uuid4(),
    )
    assert [r["requested_roles"] for r in rows] == [stored]
