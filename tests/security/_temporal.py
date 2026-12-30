"""The Temporal dev server of the scratch cluster, seen by the tests (QA-owned; S03_SECURITY_TEST_LIST.md section 3).

The server is the pinned image, started by ``tests/fixtures/s02_scratch.sh`` in the scratch cluster's own project: loopback
only, own port and volume, removed with the cluster. The SDK's time-skipping server is never used. Names, field names and
identities below are copied by hand from S03_WORKFLOW_DESIGN.md sections 2.1, 3, 4.1 and 9, not read from the product.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any, TypeVar

from google.protobuf.message import Message
from temporalio import workflow
from temporalio.api.common.v1 import Memo, Payload, SearchAttributes
from temporalio.api.enums.v1 import EventType, PendingActivityState
from temporalio.api.failure.v1 import Failure
from temporalio.api.history.v1 import HistoryEvent
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.common import RetryPolicy
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import ActivityError
from temporalio.runtime import Runtime, TelemetryConfig
from temporalio.service import RPCError, RPCStatusCode
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

from ._scratch import Scratch

T = TypeVar("T")
WORKFLOW_TYPE, TASK_QUEUE, SIGNAL, QUERY = "GoalWorkflow", "goal_control", "goal_changed", "state"
IDENTITIES = frozenset(f"revenueos-{p}" for p in ("relay", "workflow-worker", "activity-worker", "agent-worker", "monitor"))
# The server's own names: on a workflow task that it repeats because a signal came in between, and on a run that a reset ends
SERVER_IDENTITIES = {("EVENT_TYPE_WORKFLOW_TASK_FAILED", "history-service"), ("EVENT_TYPE_WORKFLOW_EXECUTION_TERMINATED", "history-resetter")}
QA_IDENTITY = "revenueos-qa"  # what a test forges is recognisable, and row 48 can tell it from the product
# Every field name that a history may hold (S03 design section 9, S04 design section 5): inputs, answers, the query's answer
ALLOWED_FIELDS = frozenset("tenant_id goal_id row_version step outcome status seconds_left steps_done parked phase run_no seconds".split())
PATCH_NAME = re.compile(r"s04-plan-[0-9]{1,4}")  # S04-SEC-05: the one search attribute and the one marker, both of ``workflow.patched``
MAX_PAYLOAD_BYTES = 1024


def workflow_id(tenant: Any, goal: Any) -> str:
    return f"goal/{str(tenant).lower()}/{str(goal).lower()}"


def until(condition: Callable[[], T], timeout: float = 30, what: str = "") -> T:
    """The first true answer. A condition that never becomes true fails the test; nothing here is skipped."""
    end = time.monotonic() + timeout
    while not (answer := condition()):
        assert time.monotonic() < end, f"not within {timeout} s: {what or getattr(condition, '__name__', 'condition')}"
        time.sleep(0.05)
    return answer


@cache
def _runtime() -> Runtime:
    return Runtime(telemetry=TelemetryConfig(logging=None))


class Temporal:
    def __init__(self, scratch: Scratch) -> None:
        self._scratch = scratch
        self.address = scratch.ok("temporal-up").strip()
        self.forged = False  # a test has used the server itself, under QA_IDENTITY, since the last clean()
        self._back = ""  # the command that brings a stopped server back

    # -- the server ---------------------------------------------------------------------------------
    @contextmanager
    def stopped(self, how: str) -> Iterator[None]:
        """``frozen``: accepts connections and answers nothing. ``killed``: refuses connections. The data stays."""
        off, on = {"frozen": ("temporal-pause", "temporal-unpause"), "killed": ("temporal-kill", "temporal-start")}[how]
        self._scratch.ok(off)
        self._back = on
        try:
            yield
        finally:
            self._scratch.ok(on)
            self._back = ""
            until(self.answers, 60, "Temporal answers again")

    def lose_everything(self) -> None:
        """W4b: the server AND its volume are gone; an empty one starts at the same address."""
        self._scratch.ok("temporal-down")
        assert self._scratch.ok("temporal-up").strip() == self.address

    def cli(self, *args: str) -> str:
        return self._scratch.ok("temporal-cli", *args)

    def clean(self) -> None:
        """After a test: the server runs, and no workflow is open. The next test has another database, so an open workflow of
        this one would look like an orphan to it."""
        if self._back:
            self._scratch.ok(self._back)
            self._back = ""
        until(self.answers, 60, "Temporal answers")

        async def terminate(c: Client) -> None:
            async for w in c.list_workflows("ExecutionStatus = 'Running'"):
                try:
                    await c.get_workflow_handle(w.id).terminate(reason="end of the test")
                except RPCError as exc:  # the list can be late: this one has ended already
                    if exc.status != RPCStatusCode.NOT_FOUND:
                        raise

        def closed() -> bool:
            self.call(terminate)
            return not self.open_workflows()

        until(closed, 30, "no open workflow")
        self.forged = False

    # -- calls --------------------------------------------------------------------------------------
    def call(self, work: Callable[[Client], Awaitable[T]], timeout: float = 60) -> T:
        async def run() -> T:
            client = await Client.connect(self.address, identity=QA_IDENTITY, data_converter=pydantic_data_converter, runtime=_runtime())
            return await work(client)

        async def limited() -> T:
            return await asyncio.wait_for(run(), timeout)

        return asyncio.run(limited())

    def answers(self) -> bool:
        async def health(c: Client) -> bool:
            return bool(await c.service_client.check_health(timeout=timedelta(seconds=2)))

        try:
            return self.call(health, 3)
        except (RPCError, RuntimeError, TimeoutError):  # not yet; the caller has a limit
            return False

    def start_workflow(self, identifier: str, argument: Any, *, kind: str = WORKFLOW_TYPE, queue: str = TASK_QUEUE) -> str:
        """A forged start, from a separate client. Returns the run ID."""
        self.forged = True

        async def start(c: Client) -> str:
            handle = await c.start_workflow(kind, argument, id=identifier, task_queue=queue)
            return str(handle.first_execution_run_id)

        return self.call(start)

    def signal(self, identifier: str, *values: Any) -> None:
        self.forged = True

        async def send(c: Client) -> None:
            handle = c.get_workflow_handle(identifier)
            for start in range(0, len(values), 200):
                await asyncio.gather(*(handle.signal(SIGNAL, v) for v in values[start:start + 200]))

        self.call(send, 300)

    def cancel(self, identifier: str) -> None:
        self.forged = True
        self.call(lambda c: c.get_workflow_handle(identifier).cancel())

    def terminate(self, identifier: str) -> None:
        self.forged = True
        self.call(lambda c: c.get_workflow_handle(identifier).terminate(reason="sec-s03"))

    def state(self, identifier: str) -> dict:
        """The query ``state``. It needs a workflow worker."""
        return self.call(lambda c: c.get_workflow_handle(identifier).query(QUERY, result_type=dict, rpc_timeout=timedelta(seconds=10)))

    def complete(self, identifier: str, argument: Any) -> None:
        """A run under this ID that has ended as completed."""
        self.forged = True

        async def run(c: Client) -> None:
            async with Worker(c, task_queue=QA_QUEUE, workflows=[QaDone], workflow_runner=UnsandboxedWorkflowRunner(), identity=QA_IDENTITY):
                await c.execute_workflow(QaDone.run, argument, id=identifier, task_queue=QA_QUEUE)

        self.call(run, 60)

    def fail_tasks(self, identifier: str, attempts: int) -> None:
        """A worker with another definition of ``GoalWorkflow`` until the open workflow task of this ID has failed so often."""
        self.forged = True

        async def run(c: Client) -> None:
            async with Worker(c, task_queue=TASK_QUEUE, workflows=[OtherGoalWorkflow], workflow_runner=UnsandboxedWorkflowRunner(),
                              identity=QA_IDENTITY):
                handle = c.get_workflow_handle(identifier)
                await handle.signal(SIGNAL, 1)
                while (await handle.describe()).raw_description.pending_workflow_task.attempt < attempts:
                    await asyncio.sleep(0.1)

        self.call(run, 90)

    # -- evidence -----------------------------------------------------------------------------------
    def open_workflows(self) -> dict[str, tuple[str, str, str]]:
        """ID -> (run ID, type, queue) of every open workflow, each one confirmed by a direct question (the list can be late)."""
        async def read(c: Client) -> dict[str, tuple[str, str, str]]:
            found = {}
            async for w in c.list_workflows("ExecutionStatus = 'Running'"):
                d = await c.get_workflow_handle(w.id).describe()
                if d.status == WorkflowExecutionStatus.RUNNING:
                    found[w.id] = (d.run_id, d.workflow_type, d.task_queue)
            return found

        return self.call(read)

    def status(self, identifier: str) -> str:
        """Name of the status of the newest run, or ``ABSENT``."""
        async def read(c: Client) -> str:
            try:
                d = await c.get_workflow_handle(identifier).describe()
            except RPCError as exc:
                if exc.status == RPCStatusCode.NOT_FOUND:
                    return "ABSENT"
                raise
            assert d.status is not None
            return d.status.name

        return self.call(read)

    def runs(self, identifier: str) -> list[str]:
        """Run IDs, oldest first."""
        async def read(c: Client) -> list[str]:
            found = [(w.start_time, w.run_id) async for w in c.list_workflows(f"WorkflowId = '{identifier}'")]
            return [run for _, run in sorted(found)]

        return self.call(read)

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)  # the server runs on this host's clock

    def all_runs(self, since: datetime) -> list[tuple[str, str]]:
        """(workflow ID, run ID) of every run started since then, open or closed."""
        async def read(c: Client) -> list[tuple[str, str]]:
            return [(w.id, w.run_id) async for w in c.list_workflows(f"StartTime >= '{since.isoformat()}'")]

        return self.call(read)

    # -- one activity, without the product's workflow -------------------------------------------------
    def activity(self, identifier: str, name: str, argument: dict, *, attempts: int = 3) -> tuple[str | dict, int]:
        """Ask the running activity worker for one activity, from a workflow of the test under ``identifier``. That is what
        anyone who reaches Temporal can do (design section 4.4). Returns (answer, or type of the final error; attempts)."""
        self.forged = True

        async def ask(c: Client) -> str | dict:
            async with Worker(c, task_queue=QA_QUEUE, workflows=[QaCall], workflow_runner=UnsandboxedWorkflowRunner(), identity=QA_IDENTITY):
                return await c.execute_workflow(QaCall.run, args=[name, argument, attempts], id=identifier, task_queue=QA_QUEUE)

        answer = self.call(ask, 120)
        [(_, _, seen, _)] = self.activities(identifier)
        return answer, seen

    def history(self, identifier: str, run: str | None = None) -> list[HistoryEvent]:
        """One run (the newest one without ``run``)."""
        async def read(c: Client) -> list[HistoryEvent]:
            return list((await c.get_workflow_handle(identifier, run_id=run).fetch_history()).events)

        return self.call(read)

    def told(self, identifiers: Iterable[str]) -> dict[str, tuple[int, set[Any]]]:
        """ID -> (number of runs, the versions in the signals of the newest run)."""
        async def one(c: Client, identifier: str) -> tuple[str, tuple[int, set[Any]]]:
            runs = [w async for w in c.list_workflows(f"WorkflowId = '{identifier}'")]
            events = (await c.get_workflow_handle(identifier).fetch_history()).events
            return identifier, (len(runs), {decode(e.workflow_execution_signaled_event_attributes.input.payloads)[0] for e in events
                                            if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED})

        async def read(c: Client) -> dict[str, tuple[int, set[Any]]]:
            return dict(await asyncio.gather(*(one(c, i) for i in identifiers)))

        return self.call(read)

    def running(self, identifier: str) -> list[tuple[str, int]]:
        """(activity, attempt) of each activity that a worker works on now."""
        return self.pending(identifier, PendingActivityState.PENDING_ACTIVITY_STATE_STARTED)

    def pending(self, identifier: str, state: int | None = None) -> list[tuple[str, int]]:
        """(activity, attempt) of each activity that has not ended, also while it waits. Empty before the workflow exists."""
        async def read(c: Client) -> list[tuple[str, int]]:
            try:
                d = await c.get_workflow_handle(identifier).describe()
            except RPCError as exc:
                if exc.status == RPCStatusCode.NOT_FOUND:
                    return []
                raise
            return [(p.activity_type.name, p.attempt) for p in d.raw_description.pending_activities if state in (None, p.state)]

        return self.call(read)

    def activities(self, identifier: str, run: str | None = None) -> list[tuple[str, dict, int, dict | None]]:
        """(activity, input, attempts, answer or None) of one run, in the order in which they were scheduled. The server
        writes the start of an activity only when it has ended, so 0 attempts means "still open"."""
        scheduled: dict[int, list] = {}
        for e in self.history(identifier, run):
            if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED:
                a = e.activity_task_scheduled_event_attributes
                scheduled[e.event_id] = [a.activity_type.name, decode(a.input.payloads)[0], 0, None]
            elif e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_STARTED:
                s = e.activity_task_started_event_attributes
                scheduled[s.scheduled_event_id][2] = s.attempt
            elif e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_COMPLETED:
                d = e.activity_task_completed_event_attributes
                scheduled[d.scheduled_event_id][3] = decode(d.result.payloads)[0]
        return [tuple(v) for v in scheduled.values()]  # type: ignore[misc]


QA_QUEUE = "qa_calls"


@workflow.defn
class QaDone:
    """Ends at once, as completed."""

    @workflow.run
    async def run(self, _: Any) -> None:
        return None


@workflow.defn(name=WORKFLOW_TYPE)
class OtherGoalWorkflow:
    """The product's workflow type with a definition that does not fit its histories (design section 10, item 5)."""

    def __init__(self) -> None:
        self._told = 0

    @workflow.signal(name=SIGNAL)
    def changed(self, _: Any) -> None:
        self._told += 1

    @workflow.run
    async def run(self, _: Any) -> None:
        await workflow.sleep(timedelta(days=1))


@workflow.defn
class QaCall:
    """One activity on the product's queue, with the times of design section 6."""

    @workflow.run
    async def run(self, name: str, argument: dict, attempts: int) -> Any:
        try:
            return await workflow.execute_activity(
                name, argument, task_queue=TASK_QUEUE, start_to_close_timeout=timedelta(seconds=10),
                retry_policy=RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=attempts))
        except ActivityError as exc:
            return getattr(exc.cause, "type", None) or type(exc.cause).__name__


def goal_ref(tenant: Any, goal: Any) -> dict[str, str]:
    return {"tenant_id": str(tenant), "goal_id": str(goal)}


def decode(payloads: Iterable[Payload]) -> list[Any]:
    return [json.loads(p.data) if p.data else None for p in payloads]


# ---------------------------------------------------------------------------
# HISTSCAN (list section 3)
# ---------------------------------------------------------------------------
def _walk(message: Message) -> Iterator[tuple[str, Any]]:
    """(field name, value) of every set field, at any depth."""
    for descriptor, value in message.ListFields():
        for item in _items(value):
            yield descriptor.name, item
            if isinstance(item, Message):
                yield from _walk(item)


def _items(value: Any) -> Iterator[Any]:
    # not ``__iter__``: the repeated fields of protobuf do not have it, so the scan would never look into them
    if isinstance(value, (str, bytes, Message)) or not hasattr(value, "__len__"):
        yield value
    elif hasattr(value, "items"):  # a map
        yield from (x for pair in value.items() for x in pair)
    else:
        yield from value


def _fields(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for name, inner in value.items():
            yield name
            yield from _fields(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _fields(inner)


def history_problems(events: Iterable[HistoryEvent], *, markers: Iterable[str] = (), forged: bool = False) -> list[str]:
    """Everything in a history that design section 9 does not allow. ``forged``: the test's own identity is expected too."""
    identities = IDENTITIES | ({QA_IDENTITY} if forged else set())
    markers = list(markers)
    problems = []
    for e in events:
        where = f"event {e.event_id} ({EventType.Name(e.event_type)})"
        text = str(e) + "".join(p.data.decode(errors="replace") for _, p in _walk(e) if isinstance(p, Payload))
        problems += [f"{where}: a marker or secret is in it" for m in markers if m in text]
        patch = _is_patch_marker(e)
        if e.event_type == EventType.EVENT_TYPE_MARKER_RECORDED and not patch:
            problems.append(f"{where}: a marker that is not the one of a patch")
        for name, value in _walk(e):
            if name == "identity" and value not in identities and (EventType.Name(e.event_type), value) not in SERVER_IDENTITIES:
                problems.append(f"{where}: identity {value!r}")
            elif isinstance(value, (Memo, SearchAttributes)) and value.ListFields() and not _names_patches(value):
                problems.append(f"{where}: {name} is set")
            elif isinstance(value, Payload) and not patch:
                problems += [f"{where}: {problem}" for problem in _payload_problems(value)]
            elif isinstance(value, Failure) and not _is_code(value.message):
                problems.append(f"{where}: failure text {value.message[:60]!r}")
    return problems


def _names_patches(value: Message) -> bool:
    """The search attribute that ``workflow.patched`` writes, alone."""
    if not isinstance(value, SearchAttributes) or set(value.indexed_fields) != {"TemporalChangeVersion"}:
        return False
    try:
        names = json.loads(value.indexed_fields["TemporalChangeVersion"].data)
    except ValueError:
        return False
    return isinstance(names, list) and bool(names) and all(isinstance(n, str) and PATCH_NAME.fullmatch(n) for n in names)


def _is_patch_marker(event: HistoryEvent) -> bool:
    """Exactly what ``workflow.patched`` writes: one payload with the name, and nothing beside it."""
    if event.event_type != EventType.EVENT_TYPE_MARKER_RECORDED:
        return False
    marker = event.marker_recorded_event_attributes
    if marker.marker_name != "core_patch" or set(marker.details) != {"patch-data"} or marker.HasField("header") or marker.HasField("failure"):
        return False
    payloads = marker.details["patch-data"].payloads
    if len(payloads) != 1:
        return False
    try:
        pairs = json.loads(payloads[0].data, object_pairs_hook=list)
    except ValueError:
        return False
    match pairs:
        case [("id", str(name)), ("deprecated", False)]:
            return PATCH_NAME.fullmatch(name) is not None
    return False


def _payload_problems(payload: Payload) -> list[str]:
    if len(payload.data) > MAX_PAYLOAD_BYTES:
        return [f"payload of {len(payload.data)} bytes"]
    if not payload.data:
        return []
    try:
        value = json.loads(payload.data)
    except ValueError:
        return ["a payload that is not JSON"]
    problems = [f"field {name!r}" for name in _fields(value) if name not in ALLOWED_FIELDS]
    if isinstance(value, str) and not _is_code(value):
        problems.append(f"text {value[:60]!r}")
    return problems


def _is_code(text: str) -> bool:
    """A fixed code, a type name, an ID, or one of the server's own short sentences about a time-out or a cancel."""
    return len(text) <= 80 and "\n" not in text and not any(c in text for c in "'\"[]{}=@")


def is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False
