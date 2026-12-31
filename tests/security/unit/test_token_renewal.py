"""S01-SEC-33: the gate renews its three tokens in a long run (``tests/revenueos_tokens.py``), and no token lives longer for it. GATE.

The command is the product's own ``revenueos-dev-token``. Where it must not run, or answers wrongly, a script of the test stands in for it."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import uuid

import pytest

import revenueos_tokens as r

pytestmark = [pytest.mark.security, pytest.mark.S01_SEC_33]
A, B = (str(uuid.UUID(int=n)) for n in (10, 11))


def _token(tenant: str = A, *, left: float, sub: str = "qa-principal-a1") -> str:
    now = int(time.time())
    body = {"iss": "i", "aud": "a", "sub": sub, "tenant_id": tenant, "roles": ["business_owner"], "iat": now, "exp": now + int(left)}
    return ".".join(["h", base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("="), "s"])


def _real(ttl: int) -> dict[str, str]:
    out = subprocess.run([str(r.COMMAND), "env", "--ttl", str(ttl)], env={**{"PATH": os.environ["PATH"], "REVENUEOS_ENV": "test"},
                         "REVENUEOS_TENANT_A_ID": A, "REVENUEOS_TENANT_B_ID": B}, capture_output=True, text=True, check=True).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


@pytest.fixture
def held(monkeypatch):
    """The environment of a gate run with the tokens that the test gives, and with a database address."""
    def _held(tokens: dict[str, str]) -> None:
        for name in r.NAMES:
            monkeypatch.setenv(name, tokens.get(name, ""))
        for name in ("REVENUEOS_TOKEN_ISSUER", "REVENUEOS_TOKEN_AUDIENCE", "REVENUEOS_TOKEN_KID", "REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS"):
            monkeypatch.delenv(name, raising=False)
        for name, value in {"REVENUEOS_ENV": "test", "REVENUEOS_TENANT_A_ID": A, "REVENUEOS_TENANT_B_ID": B,
                            "REVENUEOS_APP_DATABASE_URL": "a-database-address"}.items():
            monkeypatch.setenv(name, value)
    return _held


@pytest.fixture
def stand_in(tmp_path):
    def _stand_in(script: str):
        path = tmp_path / "command"
        path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
        path.chmod(0o700)
        return path
    return _stand_in


def test_old_tokens_are_minted_again_for_the_same_principals_and_no_longer(held) -> None:
    before = _real(30)
    held(before)
    assert r.renew_tokens() is True
    for name in r.NAMES:
        old, new = r.claims(before[name]), r.claims(os.environ[name])
        assert {k: old[k] for k in ("iss", "aud", "sub", "tenant_id", "roles")} == {k: new[k] for k in ("iss", "aud", "sub", "tenant_id", "roles")}
        assert new["exp"] - new["iat"] <= 900 and new["exp"] - time.time() > r.RENEW_BELOW_S and new["jti"] != old["jti"]
    now = {n: os.environ[n] for n in r.NAMES}
    assert r.renew_tokens() is False and {n: os.environ[n] for n in r.NAMES} == now, "a fresh token was replaced"


def test_fresh_tokens_and_texts_that_are_no_token_start_nothing(held, stand_in, tmp_path) -> None:
    ran = tmp_path / "ran"
    command = stand_in(f"touch '{ran}'\n")
    for tokens in ({n: _token(left=r.RENEW_BELOW_S + 60) for n in r.NAMES}, {n: "example-token-a" for n in r.NAMES}, {}):
        held(tokens)
        assert r.renew_tokens(command) is False and not ran.exists(), tokens
    held({r.NAMES[0]: _token(left=r.RENEW_BELOW_S - 60)})
    with pytest.raises(RuntimeError, match="somebody else"):
        r.renew_tokens(command)
    assert ran.exists(), "vacuous: the command would not have been seen"


def test_the_command_gets_no_database_address(held, stand_in, tmp_path) -> None:
    held({r.NAMES[0]: _token(left=1)})
    with pytest.raises(RuntimeError):
        r.renew_tokens(stand_in(f"env > '{tmp_path}/env'\n"))
    text = (tmp_path / "env").read_text(encoding="utf-8")
    assert "REVENUEOS_ENV=test" in text and "a-database-address" not in text


@pytest.mark.parametrize("answer, says", [("exit 3", "failed"), ("other", "somebody else")])
def test_a_wrong_answer_stops_the_run_and_changes_nothing(held, stand_in, answer, says) -> None:
    old = _token(left=1)
    held({r.NAMES[0]: old})
    script = "exit 3\n" if answer == "exit 3" else f"echo '{r.NAMES[0]}={_token(B, left=900)}'\n"
    with pytest.raises(RuntimeError, match=says):
        r.renew_tokens(stand_in(script))
    assert os.environ[r.NAMES[0]] == old
