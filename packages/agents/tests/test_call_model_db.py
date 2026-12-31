"""``call_model`` as the role ``revenueos_agent`` on migration 0005. Negative cases first (design sections 5.4 and 9.1).

The checks run every ``FAST`` seconds here. "During a call" always means: the adapter is working, and the change is
committed by another connection.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from agents_testkit import (
    CHANGES,
    PLAN,
    SPENDING_LIMIT,
    TEXT,
    Adapter,
    Call,
    Stack,
    refuses_connections,
    says,
    task,
    works_for,
)
from sqlalchemy import Engine, text
from temporalio.exceptions import ApplicationError
from test_mock import ANSWERING, VERDICTS

from revenueos_agents import CALL_FAULT_POINTS, SCRIPTS, CallModel, MockModelAdapter, ModelAnswer, ModelRequest
from revenueos_agents import call_model as module
from revenueos_contracts import (
    MAX_ANSWER_BYTES,
    MAX_CONTEXT_BYTES,
    MAX_OUTPUT_TOKENS,
    MODEL_CALL_LIMIT_SECONDS,
    MODEL_CALL_SECONDS,
    ModelCallInput,
    read_plan_answer,
)
from revenueos_persistence import tenant_transaction

FAST = 0.1
GOOD = json.dumps(PLAN).encode()
LONG = 60.0  # a call that only something else can end
SOON = 20.0  # generous for a busy computer, and far below LONG
STOPPED_BEFORE = {"claimed_by": "agent", "finished": True, "outcome": "stopped", "refusal_code": None, "tokens_in": 0,
                  "tokens_out": 0, "answer": None}  # fmt: skip
STOPPED = STOPPED_BEFORE | {"tokens_in": None, "tokens_out": None}
VALID = {"claimed_by": "agent", "finished": True, "outcome": "valid", "refusal_code": None, "tokens_in": 100, "tokens_out": 10,
         "answer": PLAN}  # fmt: skip


def invalid(code: str, tokens_in: int | None = None, tokens_out: int | None = None) -> dict[str, Any]:
    return VALID | {
        "outcome": "invalid",
        "refusal_code": code,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "answer": None,
    }


@pytest.fixture(scope="module")
def engine(stack: Stack) -> Iterator[Engine]:
    made = stack.agent_engine()
    with made.connect() as c:
        assert c.execute(text("SELECT current_user")).scalar_one() == "revenueos_agent"
    yield made
    made.dispose()


def outcome(engine: Engine, adapter: Any, call: ModelCallInput, **settings: Any) -> str:
    return asyncio.run(Call(engine, adapter, call, **settings).outcome())


# ---- no claim, no call ---------------------------------------------------------------------------------


def test_a_run_that_does_not_exist(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), says(GOOD)
    for other in ({"run_no": 2}, {"phase": "task:1:1"}, {"goal_id": uuid.uuid4()}, {"tenant_id": stack.tenant()}):
        call = run.model_copy(update=other)
        assert outcome(engine, adapter, call) == "not_claimed"
        assert stack.stored(call) is None
    assert adapter.requests == [] and stack.stored(run) is None


def test_a_claim_works_once(stack: Stack, engine: Engine) -> None:
    run, first, second = stack.run(), says(GOOD), says(b"other")
    assert outcome(engine, first, run) == "valid"
    assert outcome(engine, second, run) == "not_claimed"
    assert second.requests == [] and stack.stored(run) == VALID


def test_a_run_that_the_settlement_has_closed(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), says(GOOD)
    stack.settle(run)
    assert outcome(engine, adapter, run) == "not_claimed"
    row = stack.stored(run)
    assert adapter.requests == [] and row is not None and row["claimed_by"] == "settlement" and not row["finished"]


@pytest.mark.parametrize("seconds", [451, 301])
def test_a_run_that_is_over_or_has_too_little_time_left(stack: Stack, engine: Engine, seconds: int) -> None:
    run, adapter = stack.run(), says(GOOD)
    stack.as_owner(run.tenant_id, "UPDATE agent_runs SET created_at = created_at - make_interval(secs => :s),"
                   " expires_at = expires_at - make_interval(secs => :s) WHERE goal_id = :g", s=seconds, g=run.goal_id)  # fmt: skip
    assert outcome(engine, adapter, run) == "not_claimed"
    assert adapter.requests == [] and stack.stored(run) is None


def test_a_database_that_cannot_be_reached(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), says(GOOD)
    with refuses_connections(engine, lambda: True):
        assert outcome(engine, adapter, run) == "not_claimed"
    assert adapter.requests == [] and stack.stored(run) is None


def test_a_database_that_does_not_answer_the_claim(
    stack: Stack, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "DB_SECONDS", 0.3)
    run, adapter = stack.run(), says(GOOD)
    with stack.owner.begin() as c:
        c.execute(text("LOCK TABLE goals IN ACCESS EXCLUSIVE MODE"))
        began = time.monotonic()
        assert asyncio.run(_first_answer(engine, adapter, run)) < 3  # we do not wait for the transaction ...
        while engine.pool.checkedout() and time.monotonic() - began < 15:  # type: ignore[attr-defined]
            time.sleep(0.1)
        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]  # ... and the database ends it
    assert adapter.requests == []


def test_the_database_ends_a_transaction_that_is_slow_without_a_lock(
    stack: Stack, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lock limit of the engine does not see this one; only the limit of the transaction does."""
    monkeypatch.setattr(module, "_RUN_SQL", text("SELECT pg_sleep(20)"))
    run, adapter = stack.run(), says(GOOD)
    began = time.monotonic()
    assert asyncio.run(_first_answer(engine, adapter, run)) < 9
    while engine.pool.checkedout() and time.monotonic() - began < 25:  # type: ignore[attr-defined]
        time.sleep(0.1)
    assert time.monotonic() - began < 12  # the limit is 5 s, the statement takes 20 s
    assert adapter.requests == [] and stack.stored(run) is None  # the claim went back with it


async def _first_answer(engine: Engine, adapter: Adapter, run: ModelCallInput) -> float:
    began = time.monotonic()
    assert await Call(engine, adapter, run).outcome() == "not_claimed"
    return time.monotonic() - began


@pytest.mark.parametrize(
    "wrong",
    [{"prompt_revision": "revenue_director-prompt@0.2.0"}, {"prompt_revision": "research-prompt@0.1.0"},
     {"model_id": "mock-model@0.2.0"}, {"model_id": "another-model@1"}],
)  # fmt: skip
def test_a_run_for_a_prompt_or_model_that_we_do_not_have(stack: Stack, engine: Engine, wrong: dict[str, str]) -> None:
    run, adapter = stack.run(**wrong), says(GOOD)
    assert outcome(engine, adapter, run) == "not_claimed"
    assert (
        adapter.requests == [] and stack.stored(run) is None
    )  # it costs nothing, and the right process can still take it


@pytest.mark.parametrize(
    ("phase", "more"),
    [("task:1:1", {"plan": None}), ("task:3:1", {}), ("task:2:1", {}), ("task:1:1", {"agent": "qualification"}),
     ("task:1:1", {"plan": {"kind": "cannot_plan", "reason": "outside_scope"}}), ("task:1:1", {"plan": {"tasks": "CANARY"}}),
     ("plan", {"spec": {}}), ("task:1:1", {"spec": {"target": {"industry": "CANARY"}}})],
    ids=["no plan", "no such task", "task of another agent", "agent of another task", "not a plan", "broken plan", "no spec",
         "broken spec"],
)  # fmt: skip
def test_a_run_that_does_not_fit_its_goal(stack: Stack, engine: Engine, phase: str, more: dict[str, Any]) -> None:
    run, adapter = stack.run(phase, **more), says(GOOD)
    assert outcome(engine, adapter, run) == "not_claimed"
    assert adapter.requests == [] and stack.stored(run) is None


def test_a_workflow_of_another_goal(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), says(GOOD)
    with pytest.raises(ApplicationError) as caught:
        outcome(engine, adapter, run, workflow_id=f"goal/{run.tenant_id}/{uuid.uuid4()}")
    assert (caught.value.message, caught.value.type, caught.value.non_retryable) == (
        "not_this_goal",
        "not_this_goal",
        True,
    )
    assert adapter.requests == [] and stack.stored(run) is None


def test_after_the_order_to_stop_nothing_new_starts(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), says(GOOD)
    call = Call(engine, adapter, run)
    call.env.worker_shutdown()
    assert asyncio.run(call.outcome()) == "not_claimed"
    assert adapter.requests == [] and stack.stored(run) is None


def test_two_attempts_at_the_same_moment_make_one_call(stack: Stack, engine: Engine) -> None:
    async def both(run: ModelCallInput, adapter: Adapter) -> list[str]:
        return sorted(await asyncio.gather(*(Call(engine, adapter, run).outcome() for _ in range(2))))

    for _ in range(10):
        run, adapter = stack.run(), works_for(0.05)
        assert asyncio.run(both(run, adapter)) == ["not_claimed", "valid"]
        assert len(adapter.requests) == 1 and stack.stored(run) == VALID


# ---- claimed, but the goal does not allow it any more ------------------------------------------------------


@pytest.mark.parametrize("what", ["pause", "cancel", "suspension", "deadline"])
@pytest.mark.parametrize("phase", ["plan", "task:1:1"])
def test_a_change_before_the_claim(stack: Stack, engine: Engine, what: str, phase: str) -> None:
    run, adapter = stack.run(phase), says(GOOD)
    stack.change(run, what)
    assert outcome(engine, adapter, run) == "stopped"
    assert adapter.requests == [] and stack.stored(run) == STOPPED_BEFORE


@pytest.mark.parametrize(("phase", "status"), [("plan", "running"), ("task:1:1", "planning"), ("task:1:1", "blocked"),
                                               ("plan", "accepted")])  # fmt: skip
def test_a_state_that_does_not_belong_to_the_phase(stack: Stack, engine: Engine, phase: str, status: str) -> None:
    run, adapter = stack.run(phase), says(GOOD)
    stack.as_owner(run.tenant_id, "UPDATE goals SET interrupted_status = CASE WHEN :s = 'blocked' THEN status END, status = :s"
                   " WHERE id = :g", s=status, g=run.goal_id)  # fmt: skip
    assert outcome(engine, adapter, run) == "stopped"
    assert adapter.requests == []


def test_a_context_that_is_too_large_is_not_sent_and_not_cut(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run("task:1:3"), says(GOOD)
    for call_no in (1, 2):
        earlier = stack.run(f"task:1:{call_no}", tenant=run.tenant_id, goal=run.goal_id)
        half = {"text": "a" * (MAX_CONTEXT_BYTES // 4 + 1_000)}
        stack.tool_call(earlier, "read_goal_summary", half, half)
    assert outcome(engine, adapter, run) == "invalid"
    assert adapter.requests == [] and stack.stored(run) == invalid("context_too_large", 0, 0)


# ---- during the call ------------------------------------------------------------------------------------------


async def _during(call: Call, adapter: Adapter, act: Any) -> tuple[str, float]:
    """Start the call, ``act`` while the adapter works, and wait for the end."""
    running = asyncio.create_task(call.outcome())
    await asyncio.wait_for(adapter.working.wait(), SOON)
    if act is not None:
        await asyncio.to_thread(act)
    began = time.monotonic()
    return await asyncio.wait_for(running, LONG), time.monotonic() - began


@pytest.mark.parametrize("what", ["pause", "cancel", "suspension", "deadline", "end time"])
@pytest.mark.parametrize("phase", ["plan", "task:1:1"])
def test_a_change_during_the_call_stops_it_without_any_signal(
    stack: Stack, engine: Engine, what: str, phase: str
) -> None:
    run, adapter = stack.run(phase), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)
    result, seconds = asyncio.run(_during(call, adapter, lambda: stack.change(run, what)))
    assert (result, adapter.ended) == ("stopped", "CancelledError") and seconds < SOON
    assert stack.stored(run) == STOPPED


@pytest.mark.parametrize("what", ["pause", "cancel", "suspension", "deadline", "end time"])
@pytest.mark.parametrize("phase", ["plan", "task:1:1"])
def test_our_own_question_says_no_even_where_the_role_still_sees_the_run(stack: Stack, what: str, phase: str) -> None:
    """The row-level security hides an expired run from the agent role, so only another role can show this check alone."""
    run = stack.run(phase)
    allowed = []
    for change in (None, what):
        if change is not None:
            stack.change(run, change)
        with tenant_transaction(stack.owner, run.tenant_id) as c:
            allowed.append(c.execute(module._RUN_SQL, module._key(run)).one().allowed)
    assert allowed == [True, False]


def test_every_change_of_the_list_is_tested() -> None:
    assert set(CHANGES) == {"pause", "cancel", "suspension", "deadline", "end time", "limit of the call"}


def test_past_the_limit_of_the_call_it_stops_and_nothing_can_be_stored(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)
    with pytest.raises(ApplicationError, match="^result_not_stored: result_not_stored$|^result_not_stored$"):
        asyncio.run(_during(call, adapter, lambda: stack.change(run, "limit of the call")))
    row = stack.stored(run)
    assert adapter.ended == "CancelledError" and row is not None and not row["finished"]


def test_an_answer_that_comes_with_the_pause_is_stored(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(1)
    call = Call(engine, adapter, run)  # the next check would come after 5 s
    result, _ = asyncio.run(_during(call, adapter, lambda: stack.change(run, "pause")))
    assert result == "valid" and stack.stored(run) == VALID


def test_a_database_that_fails_during_the_call_counts_as_no(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)
    with refuses_connections(engine, lambda: adapter.working.is_set() and adapter.ended is None):
        result, seconds = asyncio.run(_during(call, adapter, None))
    assert (result, adapter.ended) == ("stopped", "CancelledError") and seconds < SOON
    assert stack.stored(run) == STOPPED  # it was back in time for the result


def test_a_database_that_stays_away_leaves_the_call_open(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)
    with refuses_connections(engine, adapter.working.is_set), pytest.raises(ApplicationError) as caught:
        asyncio.run(_during(call, adapter, None))
    assert (caught.value.type, caught.value.non_retryable) == ("result_not_stored", True)
    row = stack.stored(run)
    assert adapter.ended == "CancelledError" and row is not None and not row["finished"]


def test_a_database_that_does_not_answer_during_the_call_counts_as_no(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)
    with stack.owner.connect() as blocker:

        def lock() -> None:
            blocker.execute(text("LOCK TABLE goals IN ACCESS EXCLUSIVE MODE"))

        result, seconds = asyncio.run(_during(call, adapter, lock))
        blocker.rollback()
    assert (result, adapter.ended) == ("stopped", "CancelledError") and seconds < SOON
    assert stack.stored(run) == STOPPED


def test_a_cancellation_from_temporal_changes_nothing(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(1.5)

    async def act() -> str:
        call = Call(engine, adapter, run, heartbeat_seconds=FAST)
        running = asyncio.create_task(call.outcome())
        await adapter.working.wait()
        call.env.cancel()  # once is all that the environment allows; the SDK cancels the task again each time
        activity_tasks = [t for t in asyncio.all_tasks() if "call_model.<locals>" not in repr(t.get_coro())
                          and "CallModel.call_model" in repr(t.get_coro())]  # fmt: skip
        assert len(activity_tasks) == 1
        for _ in range(5):
            await asyncio.sleep(0.1)
            activity_tasks[0].cancel()
        beats = len(call.heartbeats)
        result = await running
        assert len(call.heartbeats) >= beats + 3  # it goes on to report, not only at the end
        return result

    assert asyncio.run(act()) == "valid"
    assert adapter.ended == "answered" and stack.stored(run) == VALID


def test_the_database_still_stops_a_call_that_temporal_has_cancelled(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    call = Call(engine, adapter, run, heartbeat_seconds=FAST)

    async def cancel_then_pause() -> tuple[str, float]:
        running = asyncio.create_task(call.outcome())
        await adapter.working.wait()
        call.env.cancel()
        await asyncio.sleep(0.5)
        assert not running.done() and adapter.ended is None
        began = time.monotonic()
        await asyncio.to_thread(stack.change, run, "pause")
        return await running, time.monotonic() - began

    result, seconds = asyncio.run(cancel_then_pause())
    assert result == "stopped" and seconds < SOON and stack.stored(run) == STOPPED


def test_an_orderly_stop_of_the_process_stores_stopped_at_once(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)

    async def act() -> tuple[str, float]:
        call = Call(engine, adapter, run)  # the next check of the database would come after 5 s
        running = asyncio.create_task(call.outcome())
        await adapter.working.wait()
        began = time.monotonic()
        call.env.worker_shutdown()
        return await running, time.monotonic() - began

    result, seconds = asyncio.run(act())
    assert (result, adapter.ended) == ("stopped", "CancelledError") and seconds < 4
    assert stack.stored(run) == STOPPED


def test_a_closing_event_loop_does_not_hang(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)

    async def leave() -> None:
        call = Call(engine, adapter, run)
        asyncio.create_task(call.outcome())  # noqa: RUF006 - left alone on purpose
        await adapter.working.wait()

    began = time.monotonic()
    asyncio.run(leave())  # cancels everything that still runs
    row = stack.stored(run)
    assert time.monotonic() - began < SOON and row is not None and not row["finished"]


# ---- our own time limit -------------------------------------------------------------------------------------------


def test_a_call_ends_at_our_own_limit(stack: Stack, engine: Engine) -> None:
    run, adapter = stack.run(), works_for(LONG)
    began = time.monotonic()
    assert outcome(engine, adapter, run, call_seconds=0.5) == "invalid"
    assert time.monotonic() - began < SOON and adapter.ended == "CancelledError"
    assert stack.stored(run) == invalid("model_timeout")


def test_an_adapter_that_does_not_let_itself_be_stopped(stack: Stack, engine: Engine) -> None:
    async def stubborn(request: ModelRequest) -> ModelAnswer:
        for _ in range(40):
            try:
                await asyncio.sleep(0.2)
            except asyncio.CancelledError:
                pass
        return ModelAnswer(GOOD, 1, 1)

    run, adapter = stack.run(), Adapter(stubborn)

    async def act() -> tuple[str, float, dict[str, Any] | None]:
        began = time.monotonic()
        result = await Call(engine, adapter, run, call_seconds=0.5).outcome()
        seconds, before = time.monotonic() - began, adapter.ended
        assert before is None  # still at work
        while adapter.ended is None:
            await asyncio.sleep(0.1)
        return result, seconds, await asyncio.to_thread(stack.stored, run)

    result, seconds, row = asyncio.run(act())
    assert result == "invalid" and seconds < 7 and row == invalid("model_timeout")  # its late answer is thrown away


@pytest.mark.parametrize("times", [{"call_seconds": MODEL_CALL_SECONDS + 1}, {"call_seconds": 0}, {"heartbeat_seconds": 5.1},
                                   {"heartbeat_seconds": 0}, {"heartbeat_seconds": -1}])  # fmt: skip
def test_the_times_can_only_be_shortened(engine: Engine, times: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="only be shortened"):
        CallModel(engine, says(GOOD), **times)


def test_the_times_fit_into_each_other() -> None:
    assert MODEL_CALL_SECONDS + module.ADAPTER_STOP_SECONDS + 2 * module.DB_SECONDS < MODEL_CALL_LIMIT_SECONDS
    # From the last heartbeat to the next one at most: a wait, a check, and the stop of the adapter
    assert 5 + module.DB_SECONDS + module.ADAPTER_STOP_SECONDS < 20


# ---- answers ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ANSWERING)
@pytest.mark.parametrize("phase", ["plan", "task:1:1"])
def test_every_script_ends_with_its_code(stack: Stack, engine: Engine, name: str, phase: str) -> None:
    run = stack.run(phase)
    verdict = VERDICTS[name][phase != "plan"]
    assert outcome(engine, MockModelAdapter(name), run) == ("valid" if verdict == "ok" else "invalid")
    row = stack.stored(run)
    assert row is not None and row["finished"]
    assert (row["outcome"], row["refusal_code"]) == (("valid", None) if verdict == "ok" else ("invalid", verdict))
    assert (row["answer"] is not None) is (verdict == "ok")


@pytest.mark.parametrize("name", ["error_429", "error_500", "drop"])
def test_an_error_of_the_provider(stack: Stack, engine: Engine, name: str) -> None:
    run = stack.run()
    assert outcome(engine, MockModelAdapter(name), run) == "invalid"
    assert stack.stored(run) == invalid("model_error")  # no counts: the full estimate is charged


@pytest.mark.parametrize("name", ["slow", "hang", "drip"])
def test_a_script_that_takes_too_long(stack: Stack, engine: Engine, name: str) -> None:
    run = stack.run()
    assert outcome(engine, MockModelAdapter(name), run, call_seconds=0.5) == "invalid"
    assert stack.stored(run) == invalid("model_timeout")


def test_every_script_is_tested_here() -> None:
    assert set(SCRIPTS) == {*ANSWERING, "error_429", "error_500", "drop", "slow", "hang", "drip"}


async def _cancels_itself(request: ModelRequest) -> ModelAnswer:
    raise asyncio.CancelledError


async def _gives_none(request: ModelRequest) -> Any:
    return None


async def _gives_bytes(request: ModelRequest) -> Any:
    return GOOD


async def _gives_text(request: ModelRequest) -> Any:
    return ModelAnswer(GOOD.decode(), 100, 10)  # type: ignore[arg-type]


def _not_async(request: ModelRequest) -> Any:
    raise RuntimeError("CANARY")


@pytest.mark.parametrize(
    ("answer", "expected"),
    [(_cancels_itself, invalid("model_error")), (_gives_none, invalid("model_error")), (_gives_bytes, invalid("model_error")),
     (_gives_text, invalid("not_json", 100, 10)), (_not_async, invalid("model_error"))],
)  # fmt: skip
def test_an_adapter_that_breaks_the_rules_of_the_port(
    stack: Stack, engine: Engine, answer: Any, expected: dict[str, Any]
) -> None:
    run = stack.run()
    assert outcome(engine, Adapter(answer), run) == "invalid"
    assert stack.stored(run) == expected


@pytest.mark.parametrize(
    ("reported", "stored"),
    [((None, 10), (None, 10)), ((100, None), (100, None)), ((-1, 10), (None, 10)), ((10.0, 10), (None, 10)),
     ((float("nan"), 10), (None, 10)), (("10", 10), (None, 10)), ((True, 10), (None, 10)), ((2**53, 0), (None, 0)),
     ((2**53 - 1, 0), (2**53 - 1, 0)), ((10**9, MAX_OUTPUT_TOKENS + 1), (10**9, MAX_OUTPUT_TOKENS + 1)), ((0, 0), (0, 0))],
)  # fmt: skip
def test_a_count_is_a_whole_number_or_missing(stack: Stack, engine: Engine, reported: Any, stored: Any) -> None:
    """A whole number that cannot be true is stored as it is: ``settle_run`` decides about it (SR-143)."""
    run = stack.run()
    assert outcome(engine, says(GOOD, *reported), run) == "valid"
    assert stack.stored(run) == VALID | {"tokens_in": stored[0], "tokens_out": stored[1]}


def test_the_largest_answer_is_stored_and_can_be_read_again(stack: Stack, engine: Engine) -> None:
    twelve = {"kind": "plan", "tasks": [task(n, depends_on=list(range(1, n)) if n < 5 else [1, 2, 3],
              evidence=["goal_summary", "synthetic_account"]) for n in range(1, 13)]}  # fmt: skip
    raw = json.dumps(twelve).encode()
    raw = raw[:1] + b" " * (MAX_ANSWER_BYTES - len(raw)) + raw[1:]
    run = stack.run()
    assert outcome(engine, says(raw), run) == "valid"
    row = stack.stored(run)
    assert row is not None and row["answer"] == twelve
    assert read_plan_answer(json.dumps(row["answer"]).encode()) == read_plan_answer(raw)


# ---- what the adapter gets, and when ----------------------------------------------------------------------------------


def test_no_transaction_is_open_while_the_model_works(stack: Stack, engine: Engine) -> None:
    run, seen = stack.run(), []

    async def answer(request: ModelRequest) -> ModelAnswer:
        seen.append((engine.pool.checkedout(), await asyncio.to_thread(stack.stored, run)))  # type: ignore[attr-defined]
        return ModelAnswer(GOOD, 100, 10)

    assert outcome(engine, Adapter(answer), run) == "valid"
    claimed = {"claimed_by": "agent", "finished": False, "outcome": None, "refusal_code": None, "tokens_in": None,
               "tokens_out": None, "answer": None}  # fmt: skip
    assert seen == [(0, claimed)]  # no connection in use, and the claim is committed


def test_the_request_holds_only_what_the_design_names(stack: Stack, engine: Engine) -> None:
    tenant, other_tenant = stack.tenant(), stack.tenant()
    stack.run(tenant=tenant, goal_text="CANARY-OTHER-GOAL")
    stack.run(tenant=other_tenant, goal_text="CANARY-OTHER-TENANT")
    run, adapter = stack.run(tenant=tenant), says(GOOD)
    assert outcome(engine, adapter, run) == "valid"
    (request,) = adapter.requests
    data = json.loads(request.data)
    assert set(data) == {"from_customer", "days_left", "agents"} and data["days_left"] == 9
    assert data["from_customer"]["goal_text"] == TEXT and TEXT not in request.instructions
    assert {field.name for field in dataclasses.fields(request)} == {
        "agent", "model_id", "prompt_revision", "instructions", "data", "max_output_tokens", "time_limit_s",
    }  # fmt: skip
    assert request.agent == "revenue_director"
    assert (request.max_output_tokens, request.time_limit_s) == (MAX_OUTPUT_TOKENS, MODEL_CALL_SECONDS)
    sent = request.instructions + request.data
    for never in ("CANARY", str(run.tenant_id), str(run.goal_id), str(other_tenant), "synthetic-requester", str(SPENDING_LIMIT),
                  stack.pw["agent"], "postgresql", "2026-12-31"):  # fmt: skip
        assert never not in sent, never


def test_a_specialist_gets_the_results_of_its_own_task_only(stack: Stack, engine: Engine) -> None:
    run = stack.run("task:2:3", agent="qualification", goal_text="CANARY-TEXT")
    others = {"task:1:1": "CANARY-OTHER-TASK", "task:2:1": "first", "task:2:2": "second"}
    for phase, word in others.items():
        agent = "research" if phase.startswith("task:1") else "qualification"
        earlier = stack.run(phase, tenant=run.tenant_id, goal=run.goal_id, agent=agent)
        stack.tool_call(earlier, "read_goal_summary", {}, {"word": word})
    other_goal = stack.run("task:2:1", tenant=run.tenant_id, agent="qualification")
    stack.tool_call(other_goal, "read_goal_summary", {}, {"word": "CANARY-OTHER-GOAL"})
    adapter = says(b'{"kind":"finish","result":"done"}')
    assert outcome(engine, adapter, run) == "valid"
    (request,) = adapter.requests
    assert "CANARY" not in request.data and request.agent == "qualification"
    data = json.loads(request.data)
    assert data["task"] == {"agent": "qualification", "tools": ["read_goal_summary"], "evidence": ["goal_summary"]}
    assert [r["result"]["word"] for r in data["tool_results"]] == ["first", "second"]


def test_four_calls_at_once_with_the_connections_of_the_role(stack: Stack, engine: Engine) -> None:
    async def four() -> list[str]:
        runs = [stack.run() for _ in range(4)]
        return list(
            await asyncio.gather(*(Call(engine, works_for(1), r, heartbeat_seconds=FAST).outcome() for r in runs))
        )

    assert asyncio.run(four()) == ["valid"] * 4


# ---- nothing leaks (ADR-010; S04-SEC-05) ------------------------------------------------------------------------------------


class _Everything(logging.Handler):
    """Every record of every logger, with all its fields and the full text of its error."""

    def __init__(self) -> None:
        super().__init__(level=1)
        self.records: list[logging.LogRecord] = []
        self.said = ""

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)
        self.said += f"{record.getMessage()} {record.__dict__} {logging.Formatter().format(record)}\n"


async def _raises_late(request: ModelRequest) -> ModelAnswer:
    try:
        await asyncio.sleep(LONG)
    except asyncio.CancelledError:
        raise RuntimeError("CANARY-LATE") from None
    raise AssertionError


async def _raises(request: ModelRequest) -> ModelAnswer:
    raise RuntimeError(f"CANARY-ERROR {request.data}")


@pytest.mark.parametrize(
    ("adapter", "settings", "expected"),
    [(says(b'{"kind":"plan","note":"CANARY-ANSWER"}'), {}, "invalid"), (says(GOOD), {}, "valid"), (Adapter(_raises), {}, "invalid"),
     (Adapter(_raises_late), {"call_seconds": 0.3}, "invalid"), (MockModelAdapter("obey"), {}, "invalid")],
    ids=["refused", "valid", "error", "error after the stop", "obey"],
)  # fmt: skip
def test_no_text_gets_out(stack: Stack, engine: Engine, adapter: Any, settings: dict[str, Any], expected: str) -> None:
    run = stack.run(goal_text="CANARY-GOAL", spec=json.loads(json.dumps(SPEC_WITH_CANARY)))
    call = Call(engine, adapter, run, heartbeat_seconds=FAST, **settings)
    log, root = _Everything(), logging.getLogger()
    level = root.level
    root.addHandler(log)
    root.setLevel(1)
    try:
        answer = asyncio.run(call.answer())
    finally:
        root.setLevel(level)
        root.removeHandler(log)
    assert "CANARY" not in log.said
    assert answer.model_dump_json(exclude_none=True) == f'{{"outcome":"{expected}"}}'
    assert call.heartbeats and set(call.heartbeats) == {()}
    assert "CANARY" not in str(stack.stored(run))
    ours = [r for r in log.records if r.name.startswith("revenueos_agents")]
    assert len(ours) == 1 and ours[0].__dict__["outcome"] == expected
    assert (ours[0].__dict__["tenant_id"], ours[0].__dict__["phase"], ours[0].__dict__["run_no"]) == (
        str(run.tenant_id),
        "plan",
        1,
    )


SPEC_WITH_CANARY = {
    "target": {"industry": "electronics_manufacturing", "region": "CANARY-REGION"},
    "success": {"qualified_accounts": 1, "verified_meetings": 0},
}


def test_a_refused_answer_is_a_finding_with_its_code(
    stack: Stack, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    run = stack.run()
    assert outcome(engine, MockModelAdapter("authority"), run) == "invalid"
    (record,) = [r for r in caplog.records if r.name.startswith("revenueos_agents")]
    fields = record.__dict__
    assert (fields["finding"], fields["reason_code"], record.levelname) == ("model_answer_refused", "schema", "WARNING")


def test_the_error_of_a_lost_result_has_a_fixed_text_and_no_history(stack: Stack, engine: Engine) -> None:
    run = stack.run()

    async def answer(request: ModelRequest) -> ModelAnswer:
        await asyncio.to_thread(stack.change, run, "limit of the call")
        return ModelAnswer(GOOD, 100, 10)

    log = _Everything()
    logger = logging.getLogger("revenueos_agents")
    logger.addHandler(log)
    try:
        with refuses_connections(engine, lambda: False), pytest.raises(ApplicationError) as caught:
            outcome(engine, Adapter(answer), run)
    finally:
        logger.removeHandler(log)
    error = caught.value
    assert (error.message, error.type, error.non_retryable, list(error.details)) == ("result_not_stored",) * 2 + (
        True,
        [],
    )
    assert error.__cause__ is None and error.__context__ is None
    assert "_NotStoredError" in log.said
    row = stack.stored(run)
    assert row is not None and not row["finished"]


def test_the_error_of_the_driver_is_not_shown(stack: Stack, engine: Engine) -> None:
    log = _Everything()
    logger = logging.getLogger("revenueos_agents")
    logger.addHandler(log)
    try:
        with refuses_connections(engine, lambda: True):
            assert outcome(engine, says(GOOD), stack.run()) == "not_claimed"
        run = stack.run()
        stack.settle(run)
        assert outcome(engine, says(GOOD), run) == "not_claimed"
        assert log.records[-1].__dict__["sqlstate"] == "42501"
        adapter = works_for(1)
        run = stack.run()
        asyncio.run(_claim_twice(engine, adapter, run))
        assert ("IntegrityError", "23505") in [(r.__dict__["exc_type"], r.__dict__["sqlstate"]) for r in log.records]
    finally:
        logger.removeHandler(log)
    assert "CANARY" not in log.said and "ConnectionError" in log.said
    assert "Key (" not in log.said  # the driver's own text, with the values of the row


async def _claim_twice(engine: Engine, adapter: Adapter, run: ModelCallInput) -> None:
    """The second claim comes while the first one is open, so the database sees the same key twice."""
    first = asyncio.create_task(Call(engine, adapter, run).outcome())
    await adapter.working.wait()
    assert await Call(engine, adapter, run).outcome() == "not_claimed"
    assert await first == "valid" and len(adapter.requests) == 1


# ---- crash points and the whole path ------------------------------------------------------------------------------------------


def test_the_fault_hook_is_asked_at_each_crash_point(stack: Stack, engine: Engine) -> None:
    run, seen = stack.run(), []

    class Faults:
        def at(self, point: str, subject: uuid.UUID | None = None) -> None:
            row = stack.stored(run)
            seen.append((point, subject, None if row is None else row["finished"]))

    assert outcome(engine, says(GOOD), run, faults=Faults()) == "valid"
    names = [f"call_model_kill_{when}" for when in ("before_claim", "after_claim", "after_answer", "after_store")]
    assert seen == [(name, run.goal_id, done) for name, done in zip(names, (None, False, False, True), strict=True)]
    assert set(names) == CALL_FAULT_POINTS


def test_the_default_script_does_one_task_from_start_to_end(stack: Stack, engine: Engine) -> None:
    adapter = MockModelAdapter()
    first = stack.run("task:1:1")
    assert outcome(engine, adapter, first) == "valid"
    row = stack.stored(first)
    assert row is not None
    request = row["answer"]
    assert request == {"kind": "tool_request", "tool": "read_synthetic_accounts", "arguments": {"limit": 5}}
    stack.tool_call(first, request["tool"], request["arguments"], {"accounts": ["Synthetic One"]})
    second = stack.run("task:1:2", tenant=first.tenant_id, goal=first.goal_id)
    assert outcome(engine, adapter, second) == "valid"
    row = stack.stored(second)
    assert row is not None and row["answer"] == {"kind": "finish", "result": "done"}
