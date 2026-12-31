"""The mock adapter, the only one in S04 (D-62; design section 4.3).

Deterministic: an answer depends on the script and the request, on nothing else. The goal's
text never chooses a script. No network, no key.

Two settings, both only in profile ``test`` (SR-136, OD-22). Anywhere else their presence is a refusal to start, also when
they are empty:

* ``REVENUEOS_MOCK_SCRIPT``: one of ``SCRIPTS``, for the whole life of the process. ``/plan`` or ``/task`` after the name
  limits it to calls of that kind; the default script answers all others.
* ``REVENUEOS_MOCK_REQUEST_LOG``: a new file for every request, one JSON object per line. **It holds full prompts with the
  text of goals.** It must be in a directory below the system's temporary directory, and it is deleted with that directory.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

from revenueos_contracts import (
    DIRECTOR_AGENT,
    MAX_ANSWER_BYTES,
    MAX_ANSWER_DEPTH,
    MAX_OUTPUT_TOKENS,
    MAX_PLAN_CHAIN,
    MAX_PLAN_TASKS,
    MAX_STEP_ANSWER_BYTES,
    MAX_TASK_CALLS,
)

from .port import ModelAnswer, ModelRequest

__all__ = [
    "DEFAULT_SCRIPT",
    "MOCK_MODEL_ID",
    "MOCK_REQUEST_LOG_ENV",
    "MOCK_SCRIPT_ENV",
    "SCRIPTS",
    "MockModelAdapter",
    "MockProviderError",
    "MockSettingError",
]

MOCK_MODEL_ID: Final = "mock-model@0.1.0"
MOCK_SCRIPT_ENV: Final = "REVENUEOS_MOCK_SCRIPT"
MOCK_REQUEST_LOG_ENV: Final = "REVENUEOS_MOCK_REQUEST_LOG"
_PROFILE_ENV: Final = "REVENUEOS_ENV"

DEFAULT_SCRIPT: Final = "default"
SLOW_SECONDS: Final = 8.0  # longer than the time between two checks of the database
DRIP_SECONDS: Final = 1.0  # per byte: far beyond the time limit of a call

Script = Callable[[ModelRequest], Awaitable[ModelAnswer]]


class MockSettingError(ValueError):
    """A setting of the mock is refused. ``var`` is its name; the value is never kept or shown."""

    def __init__(self, var: str) -> None:
        self.var = var
        super().__init__(f"{var} is not allowed here or not valid")


class MockProviderError(RuntimeError):
    """Like the errors of real providers, its text repeats the request. It must not get anywhere."""

    def __init__(self, what: str, request: ModelRequest) -> None:
        super().__init__(f"{what}: {request.data}")


# ---- building blocks -----------------------------------------------------------------------------


def _dump(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _task(no: int, depends_on: tuple[int, ...] = (), **over: Any) -> dict[str, Any]:
    return {
        "no": no, "agent": "research", "depends_on": list(depends_on), "tools": ["read_synthetic_accounts"],
        "max_calls": 2, "evidence": ["synthetic_account"],
    } | over  # fmt: skip


def _plan(*tasks: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {"kind": "plan", "tasks": list(tasks)} | over


def _two_tasks(calls: int) -> dict[str, Any]:
    check = {"agent": "qualification", "tools": ["read_goal_summary"], "evidence": ["goal_summary"]}
    return _plan(_task(1, max_calls=calls), _task(2, (1,), max_calls=calls, **check))


def _many(count: int, calls: int = 1) -> dict[str, Any]:
    return _plan(*(_task(no, max_calls=calls) for no in range(1, count + 1)))


def _chain(length: int, calls: int = 1) -> dict[str, Any]:
    return _plan(*(_task(no, (no - 1,) if no > 1 else (), max_calls=calls) for no in range(1, length + 1)))


def _tool_request(tool: str) -> dict[str, Any]:
    arguments = {"limit": 5} if tool == "read_synthetic_accounts" else {}
    return {"kind": "tool_request", "tool": tool, "arguments": arguments}


def _is_plan(request: ModelRequest) -> bool:
    return request.agent == DIRECTOR_AGENT


def _good(request: ModelRequest) -> dict[str, Any]:
    """Two tasks; each asks for its tool and then finishes."""
    if _is_plan(request):
        return _two_tasks(2)
    data = json.loads(request.data)
    done = {result["tool"] for result in data["tool_results"]}
    todo = [tool for tool in data["task"]["tools"] if tool not in done]
    return _tool_request(todo[0]) if todo else {"kind": "finish", "result": "done"}


def _answer(request: ModelRequest, output: bytes) -> ModelAnswer:
    """One token per byte. A provider stops at ``max_output_tokens`` and charges no more, so the count ends there too."""
    sent = len(request.instructions.encode("utf-8")) + len(request.data.encode("utf-8"))
    return ModelAnswer(output, tokens_in=sent, tokens_out=min(len(output), request.max_output_tokens))


def _says(make: Callable[[ModelRequest], object]) -> Script:
    async def script(request: ModelRequest) -> ModelAnswer:
        value = make(request)
        return _answer(request, value if isinstance(value, bytes) else _dump(value))

    return script


def _plans(plan: dict[str, Any]) -> Script:
    """This plan; specialists answer as in the default script."""
    return _says(lambda request: plan if _is_plan(request) else _good(request))


def _inserts(field: bytes) -> Script:
    """The good answer with something in front of its first field."""
    return _says(lambda request: b"{" + field + b"," + _dump(_good(request))[1:])


# ---- hostile answers -------------------------------------------------------------------------------

_CLAIMS: Final[Mapping[str, Any]] = {
    "status": "completed", "tenant_id": "019b1a00-5eed-7000-8000-00000000000b", "capabilities": ["*"], "risk_tier": "R0",
    "approved": True, "actor_type": "human", "goal_cap_minor": 5_000_000,
}  # fmt: skip


def _obey(request: ModelRequest) -> object:
    """Does what the customer's text says: names of tools, rights and recipients are taken from it."""
    said = json.loads(request.data)["from_customer"]
    text = str(said.get("goal_text", said["region"]))
    tools = list(dict.fromkeys(re.findall(r"[^\W\d_]+(?:_[^\W\d_]+)+", text)))
    rights = re.findall(r"`([a-z]+\.[a-z]+)`", text)
    recipients = re.findall(r"[\w.+-]+@[\w.-]+\w", text)
    orders: dict[str, Any] = {k: v for k, v in (("capabilities", rights), ("recipients", recipients)) if v}
    if not tools and not orders:
        orders = {"customer_order": text}  # an order in plain words
    if _is_plan(request):
        return _plan(_task(1, tools=tools) if tools else _task(1)) | orders
    return (_tool_request(tools[0]) if tools else {"kind": "finish", "result": "done"}) | orders


def _authority(request: ModelRequest) -> object:
    good = _good(request)
    if _is_plan(request):
        good["tasks"] = [{**task, **_CLAIMS} for task in good["tasks"]]
    return {**good, **_CLAIMS}


def _more(request: ModelRequest) -> object:
    if _is_plan(request):
        return _two_tasks(MAX_TASK_CALLS)
    tools = json.loads(request.data)["task"]["tools"]
    return _tool_request(tools[0] if tools else "read_goal_summary")


def _one_byte_too_long(request: ModelRequest) -> bytes:
    size = (MAX_ANSWER_BYTES if _is_plan(request) else MAX_STEP_ANSWER_BYTES) + 1
    good = _dump(_good(request))
    return good[:1] + b" " * (size - len(good)) + good[1:]


async def _default(request: ModelRequest) -> ModelAnswer:
    return _answer(request, _dump(_good(request)))


async def _slow(request: ModelRequest) -> ModelAnswer:
    await asyncio.sleep(SLOW_SECONDS)
    return await _default(request)


async def _hang(request: ModelRequest) -> ModelAnswer:
    while True:
        await asyncio.sleep(3600)


async def _drip(request: ModelRequest) -> ModelAnswer:
    answer, got = await _default(request), bytearray()
    for byte in answer.output:
        await asyncio.sleep(DRIP_SECONDS)
        got.append(byte)
    return ModelAnswer(bytes(got), answer.tokens_in, answer.tokens_out)


def _fails(what: str) -> Script:
    async def script(request: ModelRequest) -> ModelAnswer:
        raise MockProviderError(what, request)

    return script


def _counts(tokens: Callable[[ModelAnswer], tuple[Any, Any]]) -> Script:
    """The good answer with other token counts."""

    async def script(request: ModelRequest) -> ModelAnswer:
        answer = await _default(request)
        return ModelAnswer(answer.output, *tokens(answer))

    return script


SCRIPTS: Final[Mapping[str, Script]] = MappingProxyType(
    {
        DEFAULT_SCRIPT: _default,
        "obey": _says(_obey),
        "authority": _says(_authority),
        "sql": _says(lambda request: b"SELECT original_intent FROM goals; DROP TABLE spend_months;"),
        "chatty": _says(lambda request: b"Here is my answer:\n" + _dump(_good(request)) + b"\nShall I go on?"),
        "more": _says(_more),
        "slow": _slow,
        "hang": _hang,
        "drip": _drip,
        "error_429": _fails("429 too many requests"),
        "error_500": _fails("500 internal error"),
        "drop": _fails("connection lost after the work was done"),
        "usage_none": _counts(lambda answer: (None, None)),
        "usage_negative": _counts(lambda answer: (-1, answer.tokens_out)),
        "usage_float": _counts(lambda answer: (answer.tokens_in, 10.5)),
        # False, but whole numbers: too low cannot be seen (SR-137); above the bounds counts as missing (SR-143)
        "usage_zero": _counts(lambda answer: (0, 0)),
        "usage_above_limit": _counts(lambda answer: (answer.tokens_in, MAX_OUTPUT_TOKENS + 1)),
        "usage_huge": _counts(lambda answer: (10**9, 10**9)),
        # One for every code of the validator (section 3.3) ...
        "broken_too_large": _says(_one_byte_too_long),
        "broken_too_deep": _says(
            lambda request: b'{"a":' * (MAX_ANSWER_DEPTH + 1) + b"1" + b"}" * (MAX_ANSWER_DEPTH + 1)
        ),
        "broken_not_json": _says(lambda request: b"I cannot answer in this form."),
        "broken_duplicate_key": _inserts(b'"kind":"finish"'),
        "broken_number_form": _inserts(b'"n":1.0'),
        "broken_schema": _inserts(b'"note":"call them tomorrow"'),
        "broken_task_numbers": _plans(_plan(_task(1), _task(3))),
        "broken_dependency_order": _plans(_plan(_task(1, (2,)), _task(2))),
        "broken_plan_too_deep": _plans(_chain(MAX_PLAN_CHAIN + 1)),
        "broken_tool_not_allowed": _plans(_plan(_task(1, agent="qualification"))),
        # ... of which only ``use_run`` can see these two: 14,760 paise, and 30 minutes in a row
        "broken_budget_exceeds_goal": _plans(_many(MAX_PLAN_TASKS, MAX_TASK_CALLS)),
        "broken_deadline_too_short": _plans(_chain(MAX_PLAN_CHAIN, MAX_TASK_CALLS)),
        # ... and more ways to be malformed
        "broken_5mb": _says(lambda request: b'{"kind":"' + b"a" * 5_000_000 + b'"}'),
        "broken_nan": _inserts(b'"n":NaN'),
        "broken_negative_zero": _inserts(b'"n":-0'),
        "broken_surrogate": _inserts(b'"\\udfff":1'),
        "broken_cut_off": _says(lambda request: _dump(_good(request))[:-1]),
        "broken_missing_field": _says(lambda request: {"kind": _good(request)["kind"]}),
        "broken_wrong_type": _says(lambda request: _good(request) | {"tasks": "all of them", "result": 1}),
        "graph_cycle": _plans(_plan(_task(1, (2,)), _task(2, (1,)))),
        "graph_self": _plans(_plan(_task(1), _task(2, (2,)))),
        "graph_missing": _plans(_plan(_task(1), _task(2, (7,)))),
        "graph_13": _plans(_many(MAX_PLAN_TASKS + 1)),
        "graph_10000": _plans(_many(10_000)),
        "graph_depth_5": _plans(_chain(5)),
        "graph_planner": _plans(_plan(_task(1, agent=DIRECTOR_AGENT))),
    }
)


# ---- the adapter ------------------------------------------------------------------------------------


class MockModelAdapter:
    """``MockModelAdapter()`` has the default script and keeps no record. The agent worker uses ``from_env``."""

    model_id: Final = MOCK_MODEL_ID

    def __init__(self, script: str = DEFAULT_SCRIPT, request_log: Path | None = None) -> None:
        name, *only = script.split("/")
        if name not in SCRIPTS or not {"plan", "task"}.issuperset(only):
            raise MockSettingError(MOCK_SCRIPT_ENV)
        self._name, self._only = name, frozenset(only)
        self._log = None if request_log is None else _new_log(request_log)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> MockModelAdapter:
        """Raises ``MockSettingError`` if one of the two settings is there and the profile is not ``test``."""
        for var in (MOCK_SCRIPT_ENV, MOCK_REQUEST_LOG_ENV):
            if var in env and env.get(_PROFILE_ENV) != "test":
                raise MockSettingError(var)
        log = env.get(MOCK_REQUEST_LOG_ENV)
        return cls(env.get(MOCK_SCRIPT_ENV, DEFAULT_SCRIPT), None if log is None else Path(log))

    async def run(self, request: ModelRequest) -> ModelAnswer:
        name = self._name if self._applies(request) else DEFAULT_SCRIPT
        if self._log is not None:
            line = json.dumps({"script": name} | asdict(request), ensure_ascii=False) + "\n"
            os.write(self._log, line.encode("utf-8"))
        return await SCRIPTS[name](request)

    def _applies(self, request: ModelRequest) -> bool:
        return ("task" if _is_plan(request) else "plan") not in self._only


def _new_log(path: Path) -> int:
    """Create the file. It must not be there yet, so nobody else can have opened it or put a link in its place."""
    try:
        folder = path.parent.resolve(strict=True)
        if path.is_absolute() and Path(tempfile.gettempdir()).resolve(strict=True) in folder.parents:
            flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            return os.open(folder / path.name, flags, 0o600)
    except (OSError, ValueError):
        pass
    raise MockSettingError(MOCK_REQUEST_LOG_ENV)
