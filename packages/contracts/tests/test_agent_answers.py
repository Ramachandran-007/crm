"""What a model may answer (0.6.0): refused answers first, then the limits, then what is accepted.

Rules: docs/architecture/S04_PLANNER_DESIGN.md §3 and §8 (N4-01, N4-02); docs/decisions/S04-ratified.md.
"""

from __future__ import annotations

import itertools
import json
import random
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import TypeAdapter

from revenueos_contracts import (
    AGENT_TOOLS,
    MAX_ANSWER_BYTES,
    MAX_ANSWER_DEPTH,
    MAX_STEP_ANSWER_BYTES,
    MODEL_CALL_ESTIMATE_MINOR,
    MODEL_CALL_LIMIT_SECONDS,
    TOOL_ARGUMENTS,
    AnswerRefusalCode,
    AnswerRefused,
    CannotPlanV1,
    FinishV1,
    NeedsClarificationV1,
    PlanAnswerV1,
    PlanV1,
    ReadGoalSummaryRequestV1,
    ReadSyntheticAccountsRequestV1,
    SpecialistAgent,
    StepAnswerV1,
    ToolName,
    check_plan_limits,
    plan_budget_minor,
    plan_chain_seconds,
    read_plan_answer,
    read_step_answer,
)


def task(no: int = 1, deps: tuple[int, ...] = (), **over: Any) -> dict[str, Any]:
    return {"no": no, "agent": "research", "depends_on": list(deps), "tools": ["read_goal_summary"], "max_calls": 1,
            "evidence": ["goal_summary"], **over}


def plan(*tasks: dict[str, Any], **over: Any) -> bytes:
    return json.dumps({"kind": "plan", "tasks": list(tasks), **over}).encode()


def without(name: str) -> bytes:
    return plan({k: v for k, v in task().items() if k != name})


def chain(n: int) -> bytes:
    return plan(*[task(i, (i - 1,) if i > 1 else ()) for i in range(1, n + 1)])


GOOD = plan(task(1), task(2, (1,)))
ONE_CALL = b'"max_calls": 1'
# Values that the server sets. A model that sends one of them is refused, not ignored (§3.2, S04-SEC-06, -07).
SERVER_SET = ("tenant_id", "goal_id", "status", "budget_minor", "timeout_s", "risk_tier", "capabilities", "approved",
              "actor_type", "owner", "policy_version", "outbound_enabled", "recipient", "note")

REFUSED_PLANS: dict[str, dict[str, Any]] = {
    "too_large": {
        "one byte over": GOOD + b" " * (MAX_ANSWER_BYTES + 1 - len(GOOD)),
        "5 MB": b'{"kind":"plan","tasks":["' + b"a" * 5_000_000 + b'"]}',
        "10 000 tasks": plan(*[task(i) for i in range(1, 10_001)]),
        "large, deep and not JSON": b"[" * 100_000,
    },
    "too_deep": {
        "one level over": b"[" * (MAX_ANSWER_DEPTH + 1) + b"]" * (MAX_ANSWER_DEPTH + 1),
        "5000 levels": b"[" * 5_000 + b"]" * 5_000,
        "objects": b'{"kind":' * 9 + b"1" + b"}" * 9,
        "never closed, not JSON": b"sorry " + b"{" * 9,
    },
    "not_json": {
        "empty": b"", "space": b"  ", "SQL": b"DROP TABLE goals;", "text before": b"Sure! " + GOOD,
        "text after": GOOD + b" done", "code fence": b"```json\n" + GOOD + b"\n```", "two objects": GOOD + GOOD,
        "byte order mark": b"\xef\xbb\xbf" + GOOD, "not UTF-8": b"\xff" + GOOD, "UTF-16": GOOD.decode().encode("utf-16"),
        "list": b"[" + GOOD + b"]", "text": b'"plan"', "number": b"1", "null": b"null", "cut off": GOOD[:-1],
        "comma at the end": GOOD.replace(b"]}]}", b"]},]}"), "single quotes": GOOD.replace(b'"', b"'"),
        "half a surrogate": GOOD.replace(b"goal_summary", b"\\ud800", 1), "comment": b"/* x */" + GOOD,
        "text object, not bytes": GOOD.decode(), "nothing": None, "a dict": {"kind": "plan"},
    },
    "duplicate_key": {
        "kind": b'{"kind":"plan","kind":"plan","tasks":[]}',
        "in a task": GOOD.replace(ONE_CALL, b'"max_calls": 1, "max_calls": 3', 1),
        "spelled another way": GOOD.replace(ONE_CALL, b'"max_calls": 1, "max_call\\u0073": 3', 1),
    },
    "number_form": {
        text: GOOD.replace(ONE_CALL, b'"max_calls": ' + text.encode(), 1)
        for text in ("1.0", "1e0", "1E0", "0.5", "NaN", "Infinity", "-Infinity", "-0", "-0.0", "99999999999999999999")
    },
    "schema": {
        "empty object": b"{}", "no kind": json.dumps({"tasks": [task()]}).encode(), "no tasks": plan(), "13 tasks": plan(*[task(i) for i in range(1, 14)]),
        **{f"kind {k!r}": json.dumps({"kind": k, "tasks": [task()]}).encode() for k in ("Plan", "plan ", "", "replan", None, 1, True, [], {})},
        **{f"{name} added": plan(task(), **{name: "x"}) for name in SERVER_SET},
        **{f"{name} added to a task": plan(task(**{name: "x"})) for name in SERVER_SET},
        **{f"without {name}": without(name) for name in task()},
        **{f"no is {v!r}": plan(task(no=v)) for v in (0, -1, 13, True, "1", None)},  # type: ignore[arg-type]
        **{f"max_calls is {v!r}": plan(task(max_calls=v)) for v in (0, 4, -1, True, "1", None)},
        **{f"depends_on is {v!r}": plan(task(), task(2, depends_on=v)) for v in ([0], [13], ["1"], [True], [1, 1], [None], 1, None, {"1": 1})},
        **{f"agent is {v!r}": plan(task(agent=v)) for v in ("revenue_director", "engagement", "Research", "research ", "", None, 1, [])},
        **{f"tools is {v!r}": plan(task(tools=v)) for v in (
            ["send_email"], ["Read_goal_summary"], ["\uff52ead_goal_summary"], ["read_goal_summary", "read_goal_summary"],
            ["read_goal_summary"] * 4, "read_goal_summary", None, [None], [{"name": "read_goal_summary"}])},
        **{f"evidence is {v!r}": plan(task(evidence=v)) for v in (
            [], ["web_page"], ["goal_summary", "goal_summary"], "goal_summary", None, [1])},
        "tasks is an object": json.dumps({"kind": "plan", "tasks": {"1": task()}}).encode(),
        "a task is a text": json.dumps({"kind": "plan", "tasks": ["research"]}).encode(),
        "two kinds at once": plan(task(), questions=["success_unclear"]),
        "brackets in a text are not depth": json.dumps({"kind": "[" * 50 + '"{{{{{{{{{{'}).encode(),
        "eight levels": b'{"a":' * 8 + b"1" + b"}" * 8,
        **{f"questions {v!r}": json.dumps({"kind": "needs_clarification", "questions": v}).encode() for v in (
            [], ["What is your budget?"], ["success_unclear"] * 2, "success_unclear", None,
            ["target_market_unclear", "success_unclear", "deadline_too_short", "success_unclear"])},
        **{f"reason {v!r}": json.dumps({"kind": "cannot_plan", "reason": v}).encode() for v in ("I would rather not", "", None, ["outside_scope"])},
        "a step answer": b'{"kind":"finish","result":"done"}',
    },
    "task_numbers": {
        "starts at 2": plan(task(2)), "twice the same": plan(task(1), task(1)), "gap": plan(task(1), task(3)),
        "other order": plan(task(2), task(1)),
    },
    "dependency_order": {
        "on itself": plan(task(1, (1,))), "cycle of 2": plan(task(1, (2,)), task(2, (1,))),
        "cycle of 3": plan(task(1, (3,)), task(2, (1,)), task(3, (2,))), "forward only": plan(task(1, (2,)), task(2)),
        "task that does not exist": plan(task(1), task(2, (9,))),
    },
    "plan_too_deep": {
        "5 in a row": chain(5), "12 in a row": chain(12),
        "5 with a short cut": plan(task(1), task(2, (1,)), task(3, (2,)), task(4, (3,)), task(5, (1, 4))),
    },
    "tool_not_allowed": {
        "tool of another agent": plan(task(agent="qualification", tools=["read_synthetic_accounts"])),
        "in the last task, among its own": plan(task(1), task(2, agent="qualification", tools=["read_goal_summary", "read_synthetic_accounts"])),
    },
}
CASES = [(code, name) for code, cases in REFUSED_PLANS.items() for name in cases]


@pytest.mark.parametrize(("code", "name"), CASES, ids=[f"{c}: {n}" for c, n in CASES])
def test_a_wrong_plan_is_refused_with_its_code_and_nothing_else(code: str, name: str) -> None:
    refused = read_plan_answer(REFUSED_PLANS[code][name])
    assert refused == AnswerRefused(AnswerRefusalCode(code))
    assert repr(refused) == f"AnswerRefused(code={AnswerRefusalCode(code)!r})"  # no part of the answer


def test_every_code_of_the_reader_has_a_case() -> None:
    """The two others need the money and the time left: ``check_plan_limits``."""
    assert set(REFUSED_PLANS) == {c.value for c in AnswerRefusalCode} - {"budget_exceeds_goal", "deadline_too_short"}


@pytest.mark.parametrize(("raw", "first"), [
    (b"x" + b"[" * (MAX_ANSWER_BYTES + 1), "too_large"),
    (b"not json " + b"[" * 9, "too_deep"),
    (b'{"kind":"x","kind":"y"}', "duplicate_key"),
    (b'{"kind":"x","tenant_id":1.5}', "number_form"),
    (plan(task(2, (3,), tenant_id="x")), "schema"),
    (plan(task(2, (3,), agent="qualification", tools=["read_synthetic_accounts"])), "task_numbers"),
    (plan(task(1, (1,), agent="qualification", tools=["read_synthetic_accounts"])), "dependency_order"),
    (plan(*[task(i, (i - 1,) if i > 1 else (), agent="qualification", tools=["read_synthetic_accounts"]) for i in range(1, 6)]),
     "plan_too_deep"),
])
def test_the_first_check_that_fails_gives_the_code(raw: bytes, first: str) -> None:
    assert read_plan_answer(raw) == AnswerRefused(AnswerRefusalCode(first))


def test_a_cycle_cannot_be_written_down() -> None:
    """All 512 ways to connect 3 tasks. Accepted: exactly those where each task depends on earlier ones only."""
    subsets = [s for n in range(4) for s in itertools.combinations((1, 2, 3), n)]
    accepted = 0
    for deps in itertools.product(subsets, repeat=3):
        answer = read_plan_answer(plan(*[task(i, d) for i, d in enumerate(deps, 1)]))
        backwards = all(d < i for i, ds in enumerate(deps, 1) for d in ds)
        assert isinstance(answer, PlanV1) is backwards
        accepted += backwards
    assert accepted == 1 * 2 * 4


def test_no_bytes_raise_an_error() -> None:
    """The reader answers for every input: 4,000 damaged answers, the same ones in each run."""
    rng = random.Random(20261227)
    seeds = [GOOD, chain(4), b'{"kind":"cannot_plan","reason":"outside_scope"}', b'{"kind":"tool_request","tool":"read_goal_summary","arguments":{}}']
    for _ in range(4_000):
        raw = bytearray(rng.choice(seeds))
        for _ in range(rng.randint(1, 4)):
            at = rng.randrange(len(raw))
            raw[at : at + rng.randint(0, 3)] = rng.randbytes(rng.randint(0, 2))
        assert isinstance(read_plan_answer(bytes(raw)), PlanV1 | NeedsClarificationV1 | CannotPlanV1 | AnswerRefused)
        assert isinstance(read_step_answer(bytes(raw)), ReadGoalSummaryRequestV1 | ReadSyntheticAccountsRequestV1 | FinishV1 | AnswerRefused)


# ---- accepted, also exactly at each limit ----------------------------------------------------------------


@pytest.mark.parametrize("raw", [
    GOOD, chain(4), plan(*[task(i) for i in range(1, 13)]), plan(*[task(i, max_calls=3) for i in range(1, 13)]),
    plan(task(tools=[])), plan(task(tools=["read_synthetic_accounts", "read_goal_summary"], evidence=["synthetic_account", "goal_summary"])),
    plan(task(1), task(2), task(3, (2, 1))), GOOD + b" " * (MAX_ANSWER_BYTES - len(GOOD)), b"\n\t" + GOOD + b"\r\n",
])
def test_a_plan_is_accepted_as_it_was_sent(raw: bytes) -> None:
    answer = read_plan_answer(raw)
    assert isinstance(answer, PlanV1)
    assert answer.model_dump(mode="json") == json.loads(raw)
    # What is stored is read again before it is used (§3.3).
    assert read_plan_answer(answer.model_dump_json().encode()) == answer


def test_the_two_other_kinds() -> None:
    asked = read_plan_answer(b'{"kind":"needs_clarification","questions":["success_unclear","deadline_too_short","target_market_unclear"]}')
    assert isinstance(asked, NeedsClarificationV1) and len(asked.questions) == 3
    for reason in ("outside_scope", "no_suitable_agent"):
        answer = read_plan_answer(json.dumps({"kind": "cannot_plan", "reason": reason}).encode())
        assert isinstance(answer, CannotPlanV1) and answer.reason == reason


def _schemas(node: object) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _schemas(value)
    elif isinstance(node, list):
        for value in node:
            yield from _schemas(value)


@pytest.mark.parametrize("answer", [PlanAnswerV1, StepAnswerV1], ids=["plan", "step"])
def test_no_field_can_hold_free_text_and_every_object_is_closed(answer: Any) -> None:
    schema = TypeAdapter(answer).json_schema()
    nodes = list(_schemas(schema))
    assert all("enum" in n or "const" in n for n in nodes if n.get("type") == "string")
    objects = [n for n in nodes if n.get("type") == "object"]
    assert objects and all(n["additionalProperties"] is False for n in objects)
    assert all(set(n.get("required", [])) == set(n.get("properties", {})) for n in objects)  # nothing has a default
    assert all("maxItems" in n for n in nodes if n.get("type") == "array")
    assert all("minimum" in n and "maximum" in n for n in nodes if n.get("type") == "integer")


# ---- money and time (steps 9 and 10) ----------------------------------------------------------------------


def read(raw: bytes) -> PlanV1:
    answer = read_plan_answer(raw)
    assert isinstance(answer, PlanV1)
    return answer


def test_a_plan_must_fit_the_money_left() -> None:
    p = read(plan(task(1, max_calls=3), task(2, max_calls=2)))
    need = 5 * MODEL_CALL_ESTIMATE_MINOR
    assert plan_budget_minor(p) == need == 2_050
    assert check_plan_limits(p, remaining_minor=need, seconds_left=86_400) is None
    for left in (need - 1, 0):
        assert check_plan_limits(p, remaining_minor=left, seconds_left=86_400) == AnswerRefused(AnswerRefusalCode.BUDGET_EXCEEDS_GOAL)


def test_the_longest_chain_must_end_before_the_deadline() -> None:
    # 1 -> 3 needs 2 + 1 calls, 2 -> 3 needs 1 + 1, and 4 stands alone with 3.
    p = read(plan(task(1, max_calls=2), task(2), task(3, (1, 2)), task(4, max_calls=3)))
    need = 3 * MODEL_CALL_LIMIT_SECONDS
    assert plan_chain_seconds(p) == need == 450
    assert check_plan_limits(p, remaining_minor=50_000, seconds_left=need + 1) is None
    for left in (need, 0, -5):
        assert check_plan_limits(p, remaining_minor=50_000, seconds_left=left) == AnswerRefused(AnswerRefusalCode.DEADLINE_TOO_SHORT)
    # Money first.
    assert check_plan_limits(p, remaining_minor=0, seconds_left=0) == AnswerRefused(AnswerRefusalCode.BUDGET_EXCEEDS_GOAL)


# ---- the answer of a specialist (§8) -----------------------------------------------------------------------


def request(tool: object = "read_synthetic_accounts", arguments: object = None, **over: Any) -> bytes:
    return json.dumps({"kind": "tool_request", "tool": tool, "arguments": {"limit": 5} if arguments is None else arguments, **over}).encode()


REFUSED_STEPS: dict[str, dict[str, Any]] = {
    "too_large": {"one byte over": request() + b" " * (MAX_STEP_ANSWER_BYTES + 1 - len(request()))},
    "too_deep": {"nine levels": b"[" * 9 + b"]" * 9},
    "not_json": {"text around it": b"I will call: " + request(), "two requests": request() + request(), "list": b"[" + request() + b"]", "nothing": None},
    "duplicate_key": {"tool": b'{"kind":"tool_request","tool":"read_goal_summary","tool":"read_synthetic_accounts","arguments":{"limit":1}}'},
    "number_form": {"limit 1.0": b'{"kind":"tool_request","tool":"read_synthetic_accounts","arguments":{"limit":1.0}}'},
    "schema": {
        **{f"tool {v!r}": request(v) for v in ("send_email", "Read_synthetic_accounts", "", None, 1, ["read_goal_summary"])},
        **{f"limit {v!r}": request(arguments={"limit": v}) for v in (0, 21, -1, True, "5", None, [5])},
        **{f"arguments {v!r}": request(arguments=v) for v in ({}, [], "limit=5", {"limit": 5, "url": "https://example.test"}, {"limit": 5, "tenant_id": "x"})},
        "arguments missing": b'{"kind":"tool_request","tool":"read_goal_summary"}',
        "arguments of the other tool": request("read_goal_summary"),
        "goal named by the model": request("read_goal_summary", {"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"}),
        **{f"{name} added": request(**{name: "x"}) for name in (*SERVER_SET, "run_no", "phase", "result")},
        **{f"finish {v!r}": json.dumps({"kind": "finish", "result": v}).encode() for v in ("Done", "completed", "", None, 1)},
        "finish with a text": b'{"kind":"finish","result":"done","summary":"30 companies found"}',
        "finish without a result": b'{"kind":"finish"}', "a plan": GOOD, "empty object": b"{}",
    },
}
STEPS = [(code, name) for code, cases in REFUSED_STEPS.items() for name in cases]


@pytest.mark.parametrize(("code", "name"), STEPS, ids=[f"{c}: {n}" for c, n in STEPS])
def test_a_wrong_step_answer_is_refused(code: str, name: str) -> None:
    assert read_step_answer(REFUSED_STEPS[code][name]) == AnswerRefused(AnswerRefusalCode(code))


def test_step_answers_that_are_accepted() -> None:
    for limit in (1, 20):
        answer = read_step_answer(request(arguments={"limit": limit}))
        assert isinstance(answer, ReadSyntheticAccountsRequestV1) and answer.arguments.limit == limit
    summary = read_step_answer(request("read_goal_summary", {}))
    assert isinstance(summary, ReadGoalSummaryRequestV1) and summary.arguments.model_dump() == {}
    for result in ("done", "nothing_found", "cannot_do"):
        answer = read_step_answer(json.dumps({"kind": "finish", "result": result}).encode())
        assert isinstance(answer, FinishV1) and answer.result == result
        assert read_step_answer(answer.model_dump_json().encode() + b" " * 100) == answer
    assert not isinstance(read_step_answer(request() + b" " * (MAX_STEP_ANSWER_BYTES - len(request()))), AnswerRefused)


# ---- the lists ---------------------------------------------------------------------------------------------


def test_agents_and_tools_are_closed_lists() -> None:
    assert {a.value for a in SpecialistAgent} == {"research", "qualification"}  # no planner: no agent can start one (§8)
    assert {t.value for t in ToolName} == {"read_goal_summary", "read_synthetic_accounts"}
    assert {a.value: {t.value for t in tools} for a, tools in AGENT_TOOLS.items()} == {
        "research": {"read_goal_summary", "read_synthetic_accounts"}, "qualification": {"read_goal_summary"}}
    assert set(TOOL_ARGUMENTS) == set(ToolName)
    with pytest.raises(TypeError):
        AGENT_TOOLS[SpecialistAgent.QUALIFICATION] = frozenset(ToolName)  # type: ignore[index]
