"""``call_model`` with its real times, and with a database that freezes (design sections 5.4 to 5.6). About two minutes.

Everything runs once and side by side, in the fixture ``seen``; each test then looks at one part. Two throwaway stacks:

* ``stack``: a model that never answers, against the real 120 s; and the real 5 s for the claim and for the result, each
  against a row that another transaction holds.
* a stack of its own for the freeze. ``docker compose pause`` stops every process of PostgreSQL, while the kernel keeps the
  connections open and confirms what is sent. So nothing answers, and no TCP limit ever ends the wait.

These tests belong to the normal suite: no marker, no skip.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any

import pytest
from agents_testkit import PLAN, Adapter, Call, Stack, says, works_for
from sqlalchemy import Engine, event, text
from temporalio.exceptions import ApplicationError

from revenueos_agents import MockModelAdapter, ModelAnswer, ModelRequest
from revenueos_contracts import ModelCallInput
from revenueos_persistence import tenant_transaction

GOOD = json.dumps(PLAN).encode()
SLACK = 3.0  # for a busy computer
HEARTBEAT_TIMEOUT = 20  # of the workflow
GIVE_UP = 60.0  # far beyond every limit: a call that still runs then waits for ever
KEY = "goal_id = :goal_id AND phase = :phase AND run_no = :run_no"
UNFINISHED = {"claimed_by": "agent", "finished": False, "outcome": None, "refusal_code": None, "tokens_in": None,
              "tokens_out": None, "answer": None}  # fmt: skip


@dataclass
class Seen:
    """One activity attempt: what it said, how long it took from ``since``, and what is stored after everything."""

    run: ModelCallInput
    adapter: Any
    said: str = "still running"
    seconds: float = 0.0
    beats: list[float] = field(default_factory=list)
    row: dict[str, Any] | None = None
    again: str = ""

    async def attempt(self, engine: Engine) -> None:
        """With the constants of the product: nothing is shortened."""
        call = Call(engine, self.adapter, self.run)
        began = time.monotonic()
        self.beats = [began]
        call.env.on_heartbeat = lambda *_: self.beats.append(time.monotonic())
        try:
            self.said = await call.outcome()
        except ApplicationError as error:
            self.said = str(error.type)
        self.beats.append(time.monotonic())
        self.seconds = self.beats[-1] - began

    @property
    def longest_silence(self) -> float:
        return max(b - a for a, b in zip(self.beats, self.beats[1:], strict=False))

    @property
    def calls(self) -> int:
        return len(self.adapter.requests)


def _key(run: ModelCallInput) -> dict[str, Any]:
    return {"tenant_id": run.tenant_id, "goal_id": run.goal_id, "phase": run.phase, "run_no": run.run_no}


async def _all_transactions_have_ended(*engines: Engine) -> None:
    """``call_model`` stops waiting a moment before the database ends the transaction, so its answer is no sign of that end.
    A connection that is back in the pool is one."""
    deadline = time.monotonic() + GIVE_UP
    while sum(engine.pool.checkedout() for engine in engines):  # type: ignore[attr-defined]
        assert time.monotonic() < deadline, "a transaction never ends"
        await asyncio.sleep(0.1)


# ---- the real times ---------------------------------------------------------------------------------


async def _real_times(stack: Stack, engine: Engine) -> dict[str, Seen]:
    held: list[tuple[AbstractContextManager[Any], Any]] = []

    def hold(engine: Engine, run: ModelCallInput, sql: str) -> None:
        transaction = tenant_transaction(engine, run.tenant_id)
        transaction.__enter__().execute(text(sql), _key(run))
        held.append((transaction, None))

    async def answers_when_the_row_is_held(request: ModelRequest) -> ModelAnswer:
        await asyncio.to_thread(hold, stack.owner, store.run, f"SELECT 1 FROM model_calls WHERE {KEY} FOR UPDATE")
        return ModelAnswer(GOOD, 100, 10)

    model = Seen(stack.run(), MockModelAdapter("hang"))
    claim = Seen(stack.run(), says(GOOD))
    store = Seen(stack.run(), Adapter(answers_when_the_row_is_held))
    # The settlement is about to close the same run and has not committed yet.
    hold(stack.app, claim.run, "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by)"
         " VALUES (:tenant_id, :goal_id, :phase, :run_no, 'settlement')")  # fmt: skip
    long = asyncio.create_task(model.attempt(engine))
    try:
        await asyncio.gather(claim.attempt(engine), store.attempt(engine))
        await _all_transactions_have_ended(engine)  # before that, a row that is free again would still be written
    finally:
        for transaction, _ in held:
            transaction.__exit__(None, None, None)
    await long
    return {"model": model, "claim": claim, "store": store}


# ---- the freeze ----------------------------------------------------------------------------------------


def _as_the_agent_worker_makes_it(stack: Stack) -> Engine:
    """``revenueos_workers.db.agent_engine``, which this package may not import."""
    engine = stack.agent_engine()
    engine.hide_parameters = True

    @event.listens_for(engine, "do_connect")
    def _limit(_dialect: Any, _record: Any, _args: Any, options: dict[str, Any]) -> None:
        options["connect_timeout"] = 5
        options["tcp_user_timeout"] = 5000

    return engine


async def freeze(stack: Stack) -> dict[str, Seen]:
    """One freeze that meets five calls: two before the claim, two while the model works, one before the result is stored."""
    used, fresh = _as_the_agent_worker_makes_it(stack), _as_the_agent_worker_makes_it(stack)
    frozen, over = asyncio.Event(), asyncio.Event()

    async def answers_after_the_freeze(request: ModelRequest) -> ModelAnswer:
        await frozen.wait()
        return ModelAnswer(GOOD, 100, 10)

    async def does_not_stop(request: ModelRequest) -> ModelAnswer:
        while not over.is_set():
            try:
                await asyncio.sleep(0.2)
            except asyncio.CancelledError:
                pass
        return ModelAnswer(GOOD, 1, 1)

    calls = {
        "claim, open connection": Seen(stack.run(), says(GOOD)),
        "claim, new connection": Seen(stack.run(), says(GOOD)),
        "model": Seen(stack.run(), works_for(GIVE_UP)),
        "model that does not stop": Seen(stack.run(), Adapter(does_not_stop)),
        "store": Seen(stack.run(), Adapter(answers_after_the_freeze)),
    }
    began = {name: seen for name, seen in calls.items() if not name.startswith("claim")}
    try:
        tasks = [asyncio.create_task(seen.attempt(used)) for seen in began.values()]
        await asyncio.gather(*(seen.adapter.working.wait() for seen in began.values()))
        assert used.pool.checkedin() > 0  # type: ignore[attr-defined]  # connections that were open before the freeze
        await asyncio.to_thread(stack.compose, "pause", "postgres")
        try:
            moment = time.monotonic()
            frozen.set()
            tasks.append(asyncio.create_task(calls["claim, open connection"].attempt(used)))
            tasks.append(asyncio.create_task(calls["claim, new connection"].attempt(fresh)))
            await asyncio.wait(tasks, timeout=GIVE_UP)  # without a cancellation, which the activity would ignore
        finally:
            await asyncio.to_thread(stack.compose, "unpause", "postgres")
        await asyncio.wait(tasks, timeout=GIVE_UP)
        for seen in began.values():
            seen.seconds = seen.beats[-1] - moment
        await _all_transactions_have_ended(used, fresh)
        for seen in calls.values():  # what the late transactions have left, and then a second attempt
            seen.row = await asyncio.to_thread(stack.stored, seen.run)
            seen.again = await Call(used, seen.adapter, seen.run).outcome()
        return calls
    finally:
        over.set()
        used.dispose()
        fresh.dispose()


@pytest.fixture(scope="module")
def seen(stack: Stack, tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, dict[str, Seen]]]:
    other, engine = Stack(tmp_path_factory.mktemp("s04a6-freeze")), stack.agent_engine()
    try:
        other.up()
        with ThreadPoolExecutor(2) as threads:
            times = threads.submit(lambda: asyncio.run(_real_times(stack, engine)))
            ice = threads.submit(lambda: asyncio.run(freeze(other)))
            result = {"times": times.result(), "freeze": ice.result()}
        for one in result["times"].values():
            one.row = stack.stored(one.run)
        yield result
    finally:
        engine.dispose()
        other.down()


def test_a_model_that_never_answers_is_ended_after_the_real_120_seconds(seen: dict[str, dict[str, Seen]]) -> None:
    model = seen["times"]["model"]
    assert model.said == "invalid" and 120 <= model.seconds < 120 + SLACK
    assert len(model.beats) > 20 and model.longest_silence < 5 + SLACK
    assert model.row == UNFINISHED | {"finished": True, "outcome": "invalid", "refusal_code": "model_timeout"}


def test_a_claim_waits_for_the_real_5_seconds_only(seen: dict[str, dict[str, Seen]]) -> None:
    claim = seen["times"]["claim"]
    assert claim.said == "not_claimed" and 4.9 <= claim.seconds < 5 + SLACK
    assert claim.calls == 0 and claim.row == UNFINISHED | {"claimed_by": "settlement"}


def test_a_result_waits_for_the_real_5_seconds_only(seen: dict[str, dict[str, Seen]]) -> None:
    store = seen["times"]["store"]
    assert store.said == "result_not_stored" and 4.9 <= store.seconds < 5 + SLACK
    assert store.calls == 1 and store.row == UNFINISHED


def test_no_run_gets_a_second_call_after_the_thaw(seen: dict[str, dict[str, Seen]]) -> None:
    for name, one in seen["freeze"].items():
        assert one.again == ("valid" if one.row is None else "not_claimed"), (
            name
        )  # no row: nothing was claimed or called
        assert one.calls <= 1, name


@pytest.mark.parametrize("name", ["claim, open connection", "claim, new connection"])
def test_a_freeze_before_the_claim(seen: dict[str, dict[str, Seen]], name: str) -> None:
    """The claim can still come through after the thaw. Then it is a claim without a call, and the estimate is charged."""
    claim = seen["freeze"][name]
    assert claim.said == "not_claimed" and claim.seconds < 5 + SLACK
    assert claim.calls == (claim.row is None) and claim.row in (None, UNFINISHED)  # the second attempt's call, if any


@pytest.mark.parametrize("name", ["model", "model that does not stop"])
def test_a_freeze_while_the_model_works(seen: dict[str, dict[str, Seen]], name: str) -> None:
    """At most 5 s until the next check, 5 s for the check, 2 s for the adapter, 5 s for the result."""
    model = seen["freeze"][name]
    assert model.said == "result_not_stored" and model.seconds < 17 + SLACK
    assert model.longest_silence < HEARTBEAT_TIMEOUT - SLACK
    assert model.calls == 1 and model.row in (UNFINISHED, UNFINISHED | {"finished": True, "outcome": "stopped"})


def test_a_freeze_before_the_result_is_stored(seen: dict[str, dict[str, Seen]]) -> None:
    """The result can still come through after the thaw, whole and with its true counts, or not at all."""
    store = seen["freeze"]["store"]
    assert store.said == "result_not_stored" and store.seconds < 5 + SLACK
    late = {"finished": True, "outcome": "valid", "tokens_in": 100, "tokens_out": 10, "answer": PLAN}
    assert store.calls == 1 and store.row in (UNFINISHED, UNFINISHED | late)
