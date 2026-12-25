"""S01-SEC-66 (SEC-054, S01-R9; Q-66 (ADR-Q7)): health endpoints are minimal. No auth."""

from __future__ import annotations

import re

import pytest

from revenueos_e2e import assert_one_error, raw_http

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.S01_SEC_66]

FORBIDDEN = ("postgres", "5432", "55432", "127.0.0.1", "localhost", "revenueos_app", "revenueos_owner",
             "version", "tenant", "uvicorn", "python", "dsn")


@pytest.mark.parametrize("path", ["/health/live", "/health/ready"])
def test_health_minimal(env, path: str) -> None:
    """GET -> 200, body <= 256 bytes, no DSN, host, port, version, role name or tenant count."""
    r = raw_http(env.api_url, "GET", path, [])
    assert r.status_code == 200, r.status_code
    assert len(r.content) <= 256, len(r.content)
    text = r.text.lower()
    for word in FORBIDDEN:
        assert word not in text, f"{path} body contains {word!r}"
    port = str(urlsplit_port(env.api_url))
    assert not re.search(rf"\b{port}\b", text), "body names the API port"
    assert not re.search(r"\d+\.\d+\.\d+", text), "body carries a version-like string"
    server = r.headers.get("server")
    assert server is None or not re.search(r"\d", server)


@pytest.mark.parametrize("path", ["/health/live", "/health/ready"])
def test_health_post_is_405(env, path: str) -> None:
    """POST -> 405 method_not_allowed with Allow containing GET and not POST."""
    r = raw_http(env.api_url, "POST", path, [("Content-Length", "0")], [b""])
    assert_one_error(r, 405, "method_not_allowed", allow="GET")
    allow = {m.strip().upper() for m in r.headers["allow"].split(",")}
    assert "GET" in allow and "POST" not in allow, allow


def urlsplit_port(url: str) -> int:
    from urllib.parse import urlsplit

    return urlsplit(url).port or 80
