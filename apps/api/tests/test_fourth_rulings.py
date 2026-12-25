"""Owner's fourth ruling set (S01-ratified §8.5), API items. Implementer unit layer (D-07): QA's
black-box rows are the evidence; these are the in-repo regression guards.

* Q-99 (SRQ-2): ``REVENUEOS_FAULT_INJECT=unhandled_exception`` (test profile only) raises a plain
  unexpected exception inside request handling. The response is exactly 500 ``internal_error``
  (``ErrorV1``, ``details: null``) and neither the response nor the JSON logs contain the
  exception text (SQL-like text, a file path, a fake secret marker); the logs carry only the
  exception class name.
* tzdata: ``REVENUEOS_SPEND_WINDOW_TZ`` (default ``Asia/Kolkata``) must load, or the one startup
  guard refuses with ``spend_window_tz`` in every profile.

The Q-101 (SRQ-4) / SR-18 NFKC cases live in ``test_token_config_guard.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from api_testkit import claims
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from test_app_unit import FakeStore, goal_body

import revenueos_api.spend_window as sw
from revenueos_api.app import Runtime, create_app
from revenueos_api.config import SUPPORTED_FAULT_POINTS, Settings
from revenueos_api.dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_PATH
from revenueos_api.fault_inject import (
    UNHANDLED_FAULT_CANARIES,
    UNHANDLED_FAULT_MESSAGE,
    InjectedUnhandledError,
    build_fault_hook,
)
from revenueos_api.keys import load_verification_key, parse_verification_key
from revenueos_api.profile_safety import ProfileSafetyError, assert_profile_safety
from revenueos_api.store import DependencyUnavailable

APP = "postgresql://revenueos_app@127.0.0.1:5432/example_db"
GOOD_TOKEN_IDS = {
    "REVENUEOS_TOKEN_ISSUER": "example-issuer",
    "REVENUEOS_TOKEN_AUDIENCE": "example-audience",
    "REVENUEOS_TOKEN_KID": "example-kid",
}
TZ = "REVENUEOS_SPEND_WINDOW_TZ"
UNSET = object()

# Words that would show the exception leaked even if a canary were reworded.
LEAK_WORDS = ("Traceback", 'File "', ".py", "SELECT", "goal_requests", "/srv/", "example-srq2", "api_key",
              "INJECTED", "InjectedUnhandledError")


# ======================================================================================== Q-99 (SRQ-2)
@pytest.fixture
def unhandled_hook(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    return build_fault_hook("unhandled_exception")


@pytest.fixture
def srq2(unhandled_hook: Any, sign: Any, verifier: Any) -> tuple[FakeStore, TestClient, str]:
    store = FakeStore()
    runtime = Runtime(store=store, verifier=verifier, limit_hook=unhandled_hook, request_hook=unhandled_hook)
    client = TestClient(create_app(runtime), raise_server_exceptions=False)
    return store, client, sign(claims())


def _assert_exact_500(resp: Any) -> None:
    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/json"
    data = resp.json()
    assert set(data) == {"code", "message", "request_id", "details"}
    assert data["code"] == "internal_error" and data["details"] is None
    assert resp.headers["x-request-id"] == data["request_id"]
    assert "retry-after" not in resp.headers and "allow" not in resp.headers and "server" not in resp.headers
    exposed = resp.text + "\n" + "\n".join(f"{k}: {v}" for k, v in resp.headers.items())
    for canary in (*UNHANDLED_FAULT_CANARIES, UNHANDLED_FAULT_MESSAGE, *LEAK_WORDS):
        assert canary not in exposed, canary


def test_unhandled_point_is_supported_and_message_carries_the_canaries() -> None:
    assert "unhandled_exception" in SUPPORTED_FAULT_POINTS
    for canary in UNHANDLED_FAULT_CANARIES:
        assert canary in UNHANDLED_FAULT_MESSAGE
    # The canaries really contain what Q-99 (SRQ-2) names: SQL-like text, a file path, a secret-looking marker.
    joined = " ".join(UNHANDLED_FAULT_CANARIES)
    assert "SELECT " in joined and " FROM " in joined and "/srv/" in joined and "api_key=example-" in joined


def test_hook_raises_a_plain_unexpected_exception(unhandled_hook: Any) -> None:
    with pytest.raises(InjectedUnhandledError) as info:
        unhandled_hook.in_request()
    assert not isinstance(info.value, DependencyUnavailable)
    assert type(info.value).__mro__[1] is Exception
    assert str(info.value) == UNHANDLED_FAULT_MESSAGE
    assert unhandled_hook.forced_limit() is None
    unhandled_hook.at("after_goal_insert")  # never the DB fault point


@pytest.mark.parametrize("point", sorted(SUPPORTED_FAULT_POINTS - {"unhandled_exception"}))
def test_other_points_never_raise_in_request(monkeypatch: pytest.MonkeyPatch, point: str) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    build_fault_hook(point).in_request()


def test_post_is_exactly_500_without_leak(srq2: Any) -> None:
    store, client, tok = srq2
    resp = client.post("/v1/goals", content=json.dumps(goal_body()).encode(),
                       headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                "Idempotency-Key": "unit-key-srq2-1"})
    _assert_exact_500(resp)
    assert store.calls == []  # raised before any step: nothing read, nothing written


@pytest.mark.parametrize("headers", [{}, {"Content-Type": "text/plain"}, {"Authorization": "Bearer x"}])
def test_post_500_needs_no_valid_request(srq2: Any, headers: dict[str, str]) -> None:
    _, client, _ = srq2
    _assert_exact_500(client.post("/v1/goals", content=b"not json", headers=headers))


def test_get_is_exactly_500_without_leak(srq2: Any) -> None:
    _, client, tok = srq2
    auth = {"Authorization": f"Bearer {tok}"}
    _assert_exact_500(client.get("/v1/goals/019b1a00-5eed-7000-8000-000000000001", headers=auth))
    # S02 routes: the same fault point, the same answer.
    _assert_exact_500(client.get("/v1/goals/019b1a00-5eed-7000-8000-000000000001/events", headers=auth))
    _assert_exact_500(client.post("/v1/goals/019b1a00-5eed-7000-8000-000000000001/commands", headers=auth))


def test_500_bodies_identical_but_for_request_id(srq2: Any) -> None:
    _, client, _ = srq2
    a = client.post("/v1/goals", content=b"{}").json()
    b = client.get("/v1/goals/x").json()
    assert a["request_id"] != b["request_id"]
    assert {**a, "request_id": ""} == {**b, "request_id": ""}


def test_routing_and_health_are_unaffected(srq2: Any) -> None:
    _, client, _ = srq2
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert client.get("/v1/nope").json()["code"] == "not_found"
    r = client.put("/v1/goals", content=b"{}")
    assert r.status_code == 405 and r.headers["allow"] == "POST"


def test_logs_carry_the_type_name_only(srq2: Any, capsys: pytest.CaptureFixture[str]) -> None:
    from revenueos_api.jsonlog import configure_logging

    configure_logging("DEBUG")
    _, client, tok = srq2
    capsys.readouterr()
    client.post("/v1/goals", content=b"{}", headers={"Authorization": f"Bearer {tok}"})
    client.get("/v1/goals/019b1a00-5eed-7000-8000-000000000001")
    out = capsys.readouterr()
    text = out.out + out.err
    for canary in (*UNHANDLED_FAULT_CANARIES, UNHANDLED_FAULT_MESSAGE, "Traceback", "SELECT", "/srv/",
                   "example-srq2", "api_key"):
        assert canary not in text, canary
    lines = [line for line in out.out.splitlines() if line.strip()]
    records = [json.loads(line) for line in lines]  # every line is one JSON object
    access = [r for r in records if r.get("event") == "request"]
    errors = [r for r in records if r.get("event") == "request_exception"]
    assert [r["status"] for r in access] == [500, 500]
    for rec in access:
        assert rec["error_code"] == "internal_error" and rec["reason"] == "unhandled_exception"
        assert rec["exc_type"] == "InjectedUnhandledError"
    assert len(errors) == 2 and all(r["exc_type"] == "InjectedUnhandledError" for r in errors)
    assert {r["request_id"] for r in errors} == {r["request_id"] for r in access}


@pytest.mark.parametrize("profile", [None, "", "local", "staging", "pilot", "production"])
def test_unhandled_point_refused_outside_test(profile: str | None) -> None:
    env = {"REVENUEOS_APP_DATABASE_URL": APP, "REVENUEOS_FAULT_INJECT": "unhandled_exception", **GOOD_TOKEN_IDS}
    if profile is not None:
        env["REVENUEOS_ENV"] = profile
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_fresh(), engine=None)
    assert info.value.check == "fault_inject"


@pytest.mark.parametrize("profile", ["local", "staging", "pilot", "production", "", "TEST"])
def test_unhandled_hook_module_refuses_outside_test(monkeypatch: pytest.MonkeyPatch, profile: str) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", profile)
    with pytest.raises(RuntimeError):
        build_fault_hook("unhandled_exception")


def test_unhandled_point_accepted_in_test() -> None:
    env = {"REVENUEOS_ENV": "test", "REVENUEOS_APP_DATABASE_URL": APP, "REVENUEOS_FAULT_INJECT": "unhandled_exception"}
    assert assert_profile_safety(env, verification_key=load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH),
                                 engine=None) == "test"


def test_bootstrap_wires_the_hook_into_the_request_path() -> None:
    import ast
    import inspect

    import revenueos_api.bootstrap as bootstrap

    tree = ast.parse(inspect.getsource(bootstrap))
    kws = {k.arg: k.value for n in ast.walk(tree) if isinstance(n, ast.Call)
           and isinstance(n.func, ast.Name) and n.func.id == "Runtime" for k in n.keywords}
    assert isinstance(kws["request_hook"], ast.Name) and kws["request_hook"].id == "fault_hook"


# ======================================================================================== tzdata
def _fresh() -> Any:
    pub = Ed25519PrivateKey.generate().public_key()
    return parse_verification_key(pub.public_bytes(Encoding.Raw, PublicFormat.Raw))


PROFILES = [None, "", "local", "test", "staging", "pilot", "production"]


def _guard_env(profile: str | None, tz: object) -> dict[str, str]:
    env = {"REVENUEOS_APP_DATABASE_URL": APP, **GOOD_TOKEN_IDS}
    if profile is not None:
        env["REVENUEOS_ENV"] = profile
    if tz is not UNSET:
        assert isinstance(tz, str)
        env[TZ] = tz
    return env


def _key_for(profile: str | None) -> Any:
    return load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH) if profile in ("local", "test") else _fresh()


REFUSED_ZONES = {
    "unknown": "Mars/Olympus_Mons",
    "localtime": "localtime",  # host-dependent: a symlink to /etc/localtime on many hosts
    "empty": "",
    "blank": " ",
    "posixrules": "posixrules",
    "factory": "Factory",
    "right_tree": "right/UTC",
    "posix_tree": "posix/Asia/Kolkata",
    "padded": " Asia/Kolkata",
    "trailing_newline": "Asia/Kolkata\n",
    "absolute_path": "/etc/localtime",
    "traversal": "../zoneinfo/UTC",
    "directory": "Asia",
    "posix_tz_string": "IST-5:30",
    "offset_string": "UTC+05:30",
    "too_long": "A" * 65,
    "non_ascii": "Asia/Kolkatа",  # Cyrillic a
}


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("label", sorted(REFUSED_ZONES))
def test_spend_window_tz_refused_in_every_profile(profile: str | None, label: str) -> None:
    value = REFUSED_ZONES[label]
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_guard_env(profile, value), verification_key=_key_for(profile), engine=None)
    assert info.value.check == "spend_window_tz"
    assert "REVENUEOS_SPEND_WINDOW_TZ" in info.value.detail
    if value.strip():
        assert value.strip() not in str(info.value)  # the value is never echoed


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("tz", [UNSET, "Asia/Kolkata", "UTC"])
def test_spend_window_tz_accepted(profile: str | None, tz: object) -> None:
    expected = profile or "production"
    assert assert_profile_safety(_guard_env(profile, tz), verification_key=_key_for(profile), engine=None) == expected


def test_default_and_loaded_zone() -> None:
    assert sw.DEFAULT_SPEND_WINDOW_TZ == "Asia/Kolkata"
    assert sw.spend_window_tz_name({}) == "Asia/Kolkata"
    assert sw.spend_window_tz_name({TZ: ""}) == ""  # present-but-empty is NOT the default
    zone = sw.load_spend_window_zone("Asia/Kolkata")
    from datetime import UTC, datetime

    assert zone.key == "Asia/Kolkata"
    assert datetime(2026, 12, 12, tzinfo=UTC).astimezone(zone).utcoffset().total_seconds() == 19800  # type: ignore[union-attr]
    assert Settings.from_env({"REVENUEOS_APP_DATABASE_URL": APP}).spend_window_tz == "Asia/Kolkata"
    assert Settings.from_env({"REVENUEOS_APP_DATABASE_URL": APP, TZ: "UTC"}).spend_window_tz == "UTC"


TZDATA_BLOCKED_PROBE = """
import sys
sys.modules["tzdata"] = None  # the pinned tzdata package is unavailable (ImportError on use)
from revenueos_api.dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_PATH
from revenueos_api.keys import load_verification_key
from revenueos_api.profile_safety import ProfileSafetyError, assert_profile_safety
env = {"REVENUEOS_ENV": "test", "REVENUEOS_APP_DATABASE_URL": "postgresql://example_app@127.0.0.1:9/example_db"}
try:
    assert_profile_safety(env, verification_key=load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH), engine=None)
except ProfileSafetyError as exc:
    print(exc.check, exc.detail)
else:
    print("BOOTED")
"""


def test_missing_tzdata_package_is_refused_even_with_host_tz_data() -> None:
    """The default zone must come from the pinned tzdata package; the host's own tz database
    (present on this machine) is never a fallback."""
    out = subprocess.run([sys.executable, "-c", TZDATA_BLOCKED_PROBE], capture_output=True, text=True,
                         timeout=60, check=True)
    assert out.stdout.strip() == "spend_window_tz REVENUEOS_SPEND_WINDOW_TZ refused: tzdata_unavailable"


def test_unexpected_loader_error_also_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    import revenueos_api.profile_safety as ps

    def broken(_name: str) -> Any:
        raise TypeError("unexpected")

    monkeypatch.setattr(ps, "load_spend_window_zone", broken)
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_guard_env("test", UNSET), verification_key=_key_for("test"), engine=None)
    assert info.value.check == "spend_window_tz"


@pytest.mark.parametrize(
    "env,check",
    [
        # 5 before 6: missing token config is reported before a bad zone.
        ({"REVENUEOS_ENV": "production", "REVENUEOS_APP_DATABASE_URL": APP, TZ: "localtime"}, "token_config"),
        # 3 before 6
        ({"REVENUEOS_ENV": "staging", "REVENUEOS_FAULT_INJECT": "unhandled_exception", TZ: "", **GOOD_TOKEN_IDS},
         "fault_inject"),
        # 6 before 7: a bad zone is reported before a superuser-named DSN (nothing connected).
        ({"REVENUEOS_ENV": "test", TZ: "Mars/Olympus_Mons",
          "REVENUEOS_APP_DATABASE_URL": "postgresql://" + "post" + "gres@127.0.0.1/example_db"}, "spend_window_tz"),
    ],
)
def test_spend_window_tz_position_in_the_one_guard(env: dict[str, str], check: str) -> None:
    profile = env.get("REVENUEOS_ENV")
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_key_for(profile), engine=None)
    assert info.value.check == check


def test_engine_factory_not_called_on_tz_refusal() -> None:
    def factory() -> Any:
        pytest.fail("engine built before the spend_window_tz check")

    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_guard_env("test", "localtime"), verification_key=_key_for("test"), engine=factory)
    assert info.value.check == "spend_window_tz"


@pytest.mark.parametrize("profile", ["test", "production"])
@pytest.mark.parametrize("tz", ["Example/Canary_Zone", "localtime", ""])
def test_run_command_refuses_with_one_line(tmp_path: Path, profile: str, tz: str) -> None:
    key = tmp_path / "example_public.pem"
    key.write_bytes(Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    env.update(GOOD_TOKEN_IDS)
    env.update({
        "REVENUEOS_ENV": profile,
        "REVENUEOS_TOKEN_PUBLIC_KEY_FILE": str(key),
        # Port 9: nothing listens. The refusal must come before any connection attempt.
        "REVENUEOS_APP_DATABASE_URL": "postgresql://example_app:example-password@127.0.0.1:9/example_db",
        "REVENUEOS_DB_STARTUP_WAIT_S": "0",
        TZ: tz,
    })
    out = subprocess.run([sys.executable, "-m", "revenueos_api.cli"], env=env, capture_output=True, text=True,
                         timeout=60, check=False)
    assert out.returncode == 3, out.stderr
    assert out.stderr.strip().splitlines() == ["profile_safety_refused:spend_window_tz"]
    assert "Canary_Zone" not in out.stdout + out.stderr and "example-password" not in out.stdout + out.stderr
