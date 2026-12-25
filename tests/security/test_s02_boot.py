"""S02-SEC-19 and S02-SEC-20, the API part; S02-SEC-55, the route set. GATE.

The cases that start the relay or the purge process wait for S02-T5. ``env.py`` and the repository scan of
row 20 belong to ``packages/persistence/tests`` and ``tests/ci``.
"""

from __future__ import annotations

import os

import httpx
import pytest

from revenueos_e2e import TENANT_A_B_ENV

from ._proc import CHECK_NAMES, RUN_ENV, UNSET
from ._s02 import PURGE_DSN_ENV, RELAY_DSN_ENV, watch
from .test_profile_safety import _base, _dsn_password, assert_booted, assert_refused, keys, run_case  # noqa: F401 - fixture

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*RUN_ENV, RELAY_DSN_ENV, PURGE_DSN_ENV)]
APP_DSN_ENV = "REVENUEOS_APP_DATABASE_URL"


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def no_password(o, *names: str) -> None:
    for name in names:
        password = _dsn_password(os.environ[name])
        assert password and password not in o.stdout + o.stderr, f"the output contains the password of {name}"


@sec(19)
@sec(20)
@pytest.mark.S01_SEC_20
@pytest.mark.S01_SEC_86
@pytest.mark.parametrize("value", ["real", "empty"])
@pytest.mark.parametrize("name", [RELAY_DSN_ENV, PURGE_DSN_ENV])
@pytest.mark.parametrize("profile", ["test", "local", "production", "staging"])
def test_api_refuses_the_strings_of_other_processes(keys, profile, name, value) -> None:  # noqa: F811
    """S02-SEC-19, -20 (D-27): present, even empty, in every profile: exit 3, one line, no value."""
    key = "synthetic" if profile in ("test", "local") else "fresh"
    o = run_case(_base(keys, profile, key, **{name: os.environ[name] if value == "real" else ""}))
    assert_refused(o, "relay_or_purge_url")
    assert o.returncode == 3
    no_password(o, name)


@sec(19)
def test_check_order_around_the_new_check(keys) -> None:  # noqa: F811
    """The new check sits between ``inspector_url`` and ``fault_inject``."""
    assert CHECK_NAMES.index("inspector_url") + 1 == CHECK_NAMES.index("relay_or_purge_url") == CHECK_NAMES.index("fault_inject") - 1
    both = {RELAY_DSN_ENV: "", "REVENUEOS_INSPECTOR_DATABASE_URL": ""}
    assert_refused(run_case(_base(keys, "production", "fresh", **both)), "inspector_url")
    assert_refused(run_case(_base(keys, "production", "fresh", **{PURGE_DSN_ENV: "", "REVENUEOS_FAULT_INJECT": "rate_limited"})),
                   "relay_or_purge_url")
    assert_booted(run_case(_base(keys, "test", "synthetic")))  # control: without them the same environment boots


@sec(19)
@pytest.mark.parametrize("name", [RELAY_DSN_ENV, PURGE_DSN_ENV])
def test_api_refuses_to_run_as_another_role(keys, inspector, name) -> None:  # noqa: F811
    """S02-SEC-19 ("only with its own role"): the relay's or purge's connection string in the API's OWN variable."""
    with watch(inspector) as w:
        o = run_case(_base(keys, "test", "synthetic", **{APP_DSN_ENV: os.environ[name]}))
    no_password(o, name)
    assert_refused(o, "db_role")
    w.unchanged()


@sec(20)
@pytest.mark.parametrize("name", [RELAY_DSN_ENV, PURGE_DSN_ENV])
def test_other_names_are_no_alias_for_the_app_string(keys, name) -> None:  # noqa: F811
    """S02-SEC-20: the API without its own string does not start on another one (refused before it is read)."""
    o = run_case(_base(keys, "test", "synthetic", **{APP_DSN_ENV: UNSET, name: os.environ[APP_DSN_ENV]}))
    assert_refused(o, "relay_or_purge_url")


@sec(55)
@pytest.mark.requires_env(*TENANT_A_B_ENV)
def test_api_route_set(env) -> None:
    """S02-SEC-55 (A-03), route-set part: four routes plus health. The API serves no OpenAPI document, so every
    path is probed: for a served path a wrong method gives 405 with its exact ``Allow``; everything else is 404."""
    goal = "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"
    served = {"/v1/goals": "POST", f"/v1/goals/{goal}": "GET", f"/v1/goals/{goal}/commands": "POST", f"/v1/goals/{goal}/events": "GET"}
    unserved = ["/", "/v1", "/v1/", "/v2/goals", "/docs", "/redoc", "/openapi.json", "/metrics", "/relay", "/purge", "/v1/events",
                "/v1/commands", "/v1/audit", "/v1/outbox", f"/v1/goals/{goal}/audit", f"/v1/goals/{goal}/pause",
                f"/v1/goals/{goal}/commands/1", f"/v1/goals/{goal}/events/1", "/v1/goals/commands/events/x", "/v1/tenants"]
    with httpx.Client(base_url=env.api_url, timeout=15) as c:
        for path, method in served.items():
            r = c.request("DELETE", path)
            assert (r.status_code, r.headers.get("allow")) == (405, method), (path, r.status_code, r.headers.get("allow"))
        got = {(m, p): c.request(m, p).status_code for p in unserved for m in ("GET", "POST")}
        assert {k: v for k, v in got.items() if v != 404} == {}
        assert c.get("/health/live").status_code == 200 and c.get("/health/ready").status_code == 200
