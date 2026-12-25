"""SR-08 (check 5 ``token_config``) and SR-09 (bootstrap calls ONE guard), S01-ratified §8.4.

Outside local/test the API refuses to start when ``REVENUEOS_TOKEN_ISSUER``, ``_AUDIENCE`` or
``_KID`` is missing, empty or blank, or is a synthetic/dev value (any synthetic identifier or the
synthetic key fingerprint). Every cell of that matrix is tested, plus positive controls with
non-synthetic ``example-*`` values. No real secret or identifier is used anywhere.

Implementer unit layer (D-07): QA's boot matrix (tests/security) is the integration evidence.
"""

from __future__ import annotations

import ast
import inspect
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import revenueos_api.bootstrap as bootstrap
import revenueos_api.profile_safety as ps
from revenueos_api.config import ConfigError, Settings
from revenueos_api.dev.synthetic_key import (
    SYNTHETIC_PUBLIC_KEY_PATH,
    SYNTHETIC_PUBLIC_KEY_SHA256,
    SYNTHETIC_TOKEN_AUDIENCE,
    SYNTHETIC_TOKEN_ISSUER,
    SYNTHETIC_TOKEN_KID,
)
from revenueos_api.keys import load_verification_key, parse_verification_key
from revenueos_api.profile_safety import (
    CHECKS,
    DatabaseUnavailableAtStartup,
    ProfileSafetyError,
    assert_profile_safety,
    assert_token_config_check,
)
from revenueos_api.tokens import TokenVerifierConfig

ISS, AUD, KID = "REVENUEOS_TOKEN_ISSUER", "REVENUEOS_TOKEN_AUDIENCE", "REVENUEOS_TOKEN_KID"
GOOD = {ISS: "example-issuer", AUD: "example-audience", KID: "example-kid"}
APP = "postgresql://revenueos_app@127.0.0.1:5432/example_db"
SYNTHETIC = {ISS: SYNTHETIC_TOKEN_ISSUER, AUD: SYNTHETIC_TOKEN_AUDIENCE, KID: SYNTHETIC_TOKEN_KID}

# Profiles outside local/test. None = REVENUEOS_ENV unset (production, D-12); "" = empty (production).
NON_LOCAL = [None, "", "staging", "pilot", "production"]
LOCAL_TEST = ["local", "test"]

MISSING = object()


def _fullwidth(text: str, *, only_first: bool = False) -> str:
    """Map printable ASCII to its fullwidth compatibility form (U+FF01..U+FF5E), which NFKC folds back
    (SR-18: the reviewer's ``ｒevenueos-synthetic-issuer`` case)."""
    def fw(ch: str) -> str:
        return chr(ord(ch) + 0xFEE0) if "!" <= ch <= "~" else ch

    return fw(text[0]) + text[1:] if only_first else "".join(fw(c) for c in text)


def _fresh():
    pub = Ed25519PrivateKey.generate().public_key()
    return parse_verification_key(pub.public_bytes(Encoding.Raw, PublicFormat.Raw))


def _env(profile: str | None, **overrides: Any) -> dict[str, str]:
    env: dict[str, str] = {"REVENUEOS_APP_DATABASE_URL": APP, **GOOD}
    if profile is not None:
        env["REVENUEOS_ENV"] = profile
    for var, value in overrides.items():
        if value is MISSING:
            env.pop(var, None)
        else:
            env[var] = value
    return env


def _bad_values(var: str) -> dict[str, object]:
    """Every refused value for ``var``: missing / empty / blank / synthetic (own, case- and
    whitespace-variants, the other fields' synthetic values, the key fingerprint, derived)."""
    own = SYNTHETIC[var]
    return {
        "missing": MISSING,
        "empty": "",
        "blank": "   ",
        "tab": "\t",
        "synthetic": own,
        "synthetic_upper": own.upper(),
        "synthetic_padded": f"  {own} ",
        "synthetic_issuer": SYNTHETIC_TOKEN_ISSUER,
        "synthetic_audience": SYNTHETIC_TOKEN_AUDIENCE,
        "synthetic_kid": SYNTHETIC_TOKEN_KID,
        "fingerprint": SYNTHETIC_PUBLIC_KEY_SHA256,
        "fingerprint_upper": SYNTHETIC_PUBLIC_KEY_SHA256.upper(),
        "derived_issuer": SYNTHETIC_TOKEN_ISSUER + "-v2",
        "derived_kid": "kid-" + SYNTHETIC_TOKEN_KID,
        "derived_fingerprint": "sha256:" + SYNTHETIC_PUBLIC_KEY_SHA256,
        # Q-101 (SRQ-4) / SR-18: NFKC before trimming and case-folding.
        "fullwidth_first": _fullwidth(own, only_first=True),
        "fullwidth_all": _fullwidth(own),
        "fullwidth_upper_padded": "\u3000" + _fullwidth(own.upper()) + " ",
        "fullwidth_other_field": _fullwidth(SYNTHETIC_TOKEN_ISSUER if var != ISS else SYNTHETIC_TOKEN_KID),
        "fullwidth_derived": "example-" + _fullwidth(SYNTHETIC_TOKEN_KID, only_first=True) + "-v2",
        "fullwidth_fingerprint": _fullwidth(SYNTHETIC_PUBLIC_KEY_SHA256[:8]) + SYNTHETIC_PUBLIC_KEY_SHA256[8:],
    }


MATRIX = [
    pytest.param(profile, var, value, id=f"{profile!r}-{var.rsplit('_', 1)[-1].lower()}-{label}")
    for profile in NON_LOCAL
    for var in (ISS, AUD, KID)
    for label, value in _bad_values(var).items()
]


# -- check 5 matrix ------------------------------------------------------------------------------
@pytest.mark.parametrize("profile,var,value", MATRIX)
def test_token_config_refused_outside_local_test(profile: str | None, var: str, value: object) -> None:
    env = _env(profile, **{var: value})
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_fresh(), engine=None)
    assert info.value.check == "token_config"
    assert var in info.value.detail  # names the variable ...
    if isinstance(value, str) and value.strip():
        assert value.strip() not in str(info.value)  # ... never the value


@pytest.mark.parametrize("profile", NON_LOCAL)
@pytest.mark.parametrize("missing", [(ISS, AUD, KID), (ISS, AUD), (AUD, KID)])
def test_several_missing_still_refused(profile: str | None, missing: tuple[str, ...]) -> None:
    env = _env(profile, **dict.fromkeys(missing, MISSING))
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_fresh(), engine=None)
    assert info.value.check == "token_config"


@pytest.mark.parametrize("profile", NON_LOCAL)
def test_all_three_synthetic_refused(profile: str | None) -> None:
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_env(profile, **SYNTHETIC), verification_key=_fresh(), engine=None)
    assert info.value.check == "token_config"


# -- positive controls ---------------------------------------------------------------------------
@pytest.mark.parametrize("profile", NON_LOCAL)
@pytest.mark.parametrize(
    "values",
    [
        GOOD,
        {ISS: "https://example-idp.example/", AUD: "example-revenueos", KID: "example-2027-01"},
        # The synthetic AUDIENCE word inside a longer value is allowed (only exact equality refused).
        {ISS: "example-issuer", AUD: SYNTHETIC_TOKEN_AUDIENCE + "-example", KID: "example-kid"},
        # NFKC is a comparison form only: a non-synthetic fullwidth value is still accepted.
        {ISS: _fullwidth("example-issuer"), AUD: "example-audience", KID: _fullwidth("example-kid")},
    ],
)
def test_non_synthetic_values_pass_outside_local_test(profile: str | None, values: dict[str, str]) -> None:
    expected = "production" if not profile else profile
    assert assert_profile_safety(_env(profile, **values), verification_key=_fresh(), engine=None) == expected


@pytest.mark.parametrize("profile", LOCAL_TEST)
@pytest.mark.parametrize("values", [{ISS: MISSING, AUD: MISSING, KID: MISSING}, SYNTHETIC, {ISS: "", AUD: "", KID: ""}])
def test_local_and_test_keep_synthetic_defaults(profile: str, values: dict[str, object]) -> None:
    env = _env(profile, **values)
    syn = load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH)
    assert assert_profile_safety(env, verification_key=syn, engine=None) == profile
    s = Settings.from_env(env)
    assert (s.token_issuer, s.token_audience, s.token_kid) == (
        SYNTHETIC_TOKEN_ISSUER, SYNTHETIC_TOKEN_AUDIENCE, SYNTHETIC_TOKEN_KID)


# -- ordering within the one guard ---------------------------------------------------------------
def test_check_names_and_order() -> None:
    assert CHECKS == (
        "unknown_profile",
        "inspector_url",
        "relay_or_purge_url",  # S02: every profile; the strings of the relay and purge processes
        "fault_inject",
        "synthetic_key",
        "token_config",
        "spend_window_tz",  # §8.5 "tzdata": every profile, before anything is connected
        "db_role",
    )


def test_sr18_reviewer_case_fullwidth_r_is_refused_in_staging() -> None:
    """SR-18 (§8.3 R17) booted ``ｒ`` + ``evenueos-synthetic-issuer`` in staging; NFKC now refuses it."""
    value = "\uff52" + SYNTHETIC_TOKEN_ISSUER[1:]
    assert SYNTHETIC_TOKEN_ISSUER[0] == "r" and value != SYNTHETIC_TOKEN_ISSUER
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_env("staging", **{ISS: value}), verification_key=_fresh(), engine=None)
    assert info.value.check == "token_config" and value not in str(info.value)


@pytest.mark.parametrize(
    "value,refused",
    [
        (SYNTHETIC_TOKEN_ISSUER, True),
        ("  " + SYNTHETIC_TOKEN_ISSUER.upper() + "\t", True),  # trim + case-fold
        ("\uff52" + SYNTHETIC_TOKEN_ISSUER[1:], True),  # fullwidth (NFKC)
        (SYNTHETIC_TOKEN_ISSUER.replace("-", "\ufe63"), True),  # small hyphen-minus (NFKC -> "-")
        ("\u3000" + SYNTHETIC_TOKEN_ISSUER, True),  # ideographic space (NFKC -> " ", then trimmed)
        ("example-issuer", False),
    ],
)
def test_comparison_is_nfkc_trimmed_and_casefolded(value: str, refused: bool) -> None:
    env = {ISS: value, AUD: "example-audience", KID: "example-kid"}
    if refused:
        with pytest.raises(ProfileSafetyError):
            assert_token_config_check("production", env)
    else:
        assert_token_config_check("production", env)


@pytest.mark.parametrize(
    "env,key,check",
    [
        (_env("production", **{ISS: MISSING}), "syn", "synthetic_key"),  # 4 before 5
        (_env("production", REVENUEOS_INSPECTOR_DATABASE_URL="", **{ISS: MISSING}), "fresh", "inspector_url"),
        (_env("staging", REVENUEOS_FAULT_INJECT="rate_limited", **{KID: MISSING}), "fresh", "fault_inject"),
        (_env("prod", **{KID: MISSING}), "fresh", "unknown_profile"),
        # 5 before 6: a superuser-named DSN with missing token config reports token_config first.
        (_env("production", REVENUEOS_APP_DATABASE_URL="postgresql://" + "post" + "gres@127.0.0.1/example_db",
              **{AUD: MISSING}), "fresh", "token_config"),
    ],
)
def test_first_failing_check_wins(env: dict[str, str], key: str, check: str) -> None:
    k = load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH) if key == "syn" else _fresh()
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=k, engine=None)
    assert info.value.check == check


def test_check_function_reads_raw_env_not_defaults() -> None:
    assert_token_config_check("test", {})  # local/test: no requirement
    with pytest.raises(ProfileSafetyError):
        assert_token_config_check("production", {})


# -- no silent fallback (config.py) and verifier defence in depth -------------------------------
@pytest.mark.parametrize("profile", NON_LOCAL)
def test_settings_have_no_synthetic_fallback_outside_local_test(profile: str | None) -> None:
    s = Settings.from_env(_env(profile, **dict.fromkeys((ISS, AUD, KID), MISSING)))
    assert (s.token_issuer, s.token_audience, s.token_kid) == ("", "", "")
    s = Settings.from_env(_env(profile))
    assert (s.token_issuer, s.token_audience, s.token_kid) == ("example-issuer", "example-audience", "example-kid")


@pytest.mark.parametrize("field", ["issuer", "audience", "kid"])
@pytest.mark.parametrize("value", ["", "  "])
def test_verifier_refuses_empty_identifiers(field: str, value: str) -> None:
    kw: dict[str, Any] = {"issuer": "example-issuer", "audience": "example-audience", "kid": "example-kid"}
    kw[field] = value
    with pytest.raises(ValueError):
        TokenVerifierConfig(key=_fresh(), skew_seconds=0, max_lifetime_seconds=900, **kw)


def test_verifier_from_env_has_no_fallback_outside_local_test() -> None:
    with pytest.raises(ValueError):
        TokenVerifierConfig.from_env({"REVENUEOS_ENV": "production"})
    cfg = TokenVerifierConfig.from_env({"REVENUEOS_ENV": "test"})
    assert (cfg.issuer, cfg.audience, cfg.kid) == (SYNTHETIC_TOKEN_ISSUER, SYNTHETIC_TOKEN_AUDIENCE, SYNTHETIC_TOKEN_KID)


# -- SR-09: bootstrap runs exactly the one guard -------------------------------------------------
COMPONENT_CHECKS = (
    "assert_env_profile_safety",
    "assert_synthetic_key_check",
    "assert_token_config_check",
    "assert_spend_window_tz_check",
    "load_spend_window_zone",
    "assert_dsn_roles_distinct",
    "assert_db_role_check",
)


def test_bootstrap_source_calls_no_component_check() -> None:
    tree = ast.parse(inspect.getsource(bootstrap))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    for name in COMPONENT_CHECKS:
        assert name not in names, f"bootstrap must not use {name} itself (SR-09)"
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "assert_profile_safety"]
    assert len(calls) == 1


@pytest.fixture
def fresh_key_file(tmp_path: Path) -> str:
    f = tmp_path / "example_public.pem"
    f.write_bytes(Ed25519PrivateKey.generate().public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    return str(f)


def test_build_runtime_calls_the_guard_once_with_an_engine_factory(monkeypatch, fresh_key_file: str) -> None:
    calls: list[dict[str, Any]] = []

    def spy(env: Any, **kw: Any) -> str:
        calls.append(kw)
        raise ProfileSafetyError("token_config", "spy refusal")

    monkeypatch.setattr(bootstrap, "assert_profile_safety", spy)
    monkeypatch.setattr(bootstrap, "create_app_engine", lambda *a, **k: pytest.fail("engine built before the guard"))
    with pytest.raises(ProfileSafetyError):
        bootstrap.build_runtime(_env("production", REVENUEOS_TOKEN_PUBLIC_KEY_FILE=fresh_key_file))
    assert len(calls) == 1
    assert callable(calls[0]["engine"]) and calls[0]["db_wait_s"] == 30


@pytest.mark.parametrize("var", [ISS, AUD, KID])
def test_build_runtime_refuses_token_config_without_building_an_engine(monkeypatch, fresh_key_file: str,
                                                                        var: str) -> None:
    monkeypatch.setattr(bootstrap, "create_app_engine", lambda *a, **k: pytest.fail("engine built on refusal"))
    env = _env("staging", REVENUEOS_TOKEN_PUBLIC_KEY_FILE=fresh_key_file, **{var: MISSING})
    with pytest.raises(ProfileSafetyError) as info:
        bootstrap.build_runtime(env)
    assert info.value.check == "token_config"


class _FakeEngine:
    def __init__(self) -> None:
        self.disposed = 0

    def dispose(self) -> None:
        self.disposed += 1


def test_engine_disposed_when_the_connected_role_check_refuses(monkeypatch) -> None:
    eng = _FakeEngine()

    def refuse(_engine: Any, _env: Any) -> None:
        raise ProfileSafetyError("db_role", "runtime DB role refused: example")

    monkeypatch.setattr(ps, "assert_db_role_check", refuse)
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_env("production"), verification_key=_fresh(), engine=lambda: eng)  # type: ignore[arg-type,return-value]
    assert info.value.check == "db_role" and eng.disposed == 1


def test_db_wait_gives_up_with_database_unavailable(monkeypatch) -> None:
    import sqlalchemy.exc as sa_exc

    eng = _FakeEngine()

    def unavailable(_engine: Any, _env: Any) -> None:
        raise sa_exc.OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(ps, "assert_db_role_check", unavailable)
    with pytest.raises(DatabaseUnavailableAtStartup):
        assert_profile_safety(_env("test"), verification_key=_fresh(), engine=lambda: eng, db_wait_s=0)  # type: ignore[arg-type,return-value]
    assert eng.disposed == 1


def test_factory_not_called_when_a_pre_connect_check_refuses() -> None:
    def factory() -> Any:
        pytest.fail("engine factory called before checks 1-5 / 6 pre-connect passed")

    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(_env("production", **{KID: SYNTHETIC_TOKEN_KID}), verification_key=_fresh(), engine=factory)
    assert info.value.check == "token_config"


# -- the run command (H-SEC-1): one stderr line, exit 3, no port, no DB --------------------------
@pytest.mark.parametrize("var", [ISS, AUD, KID])
def test_run_command_refuses_with_one_line(fresh_key_file: str, var: str) -> None:
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    env.update(_env("staging", REVENUEOS_TOKEN_PUBLIC_KEY_FILE=fresh_key_file, **{var: SYNTHETIC[var]}))
    env["REVENUEOS_APP_DATABASE_URL"] = "postgresql://example_app:example-password@127.0.0.1:9/example_db"
    out = subprocess.run([sys.executable, "-m", "revenueos_api.cli"], env=env, capture_output=True, text=True,
                         timeout=60, check=False)
    assert out.returncode == 3
    assert out.stderr.strip().splitlines() == ["profile_safety_refused:token_config"]
    assert "example-password" not in out.stdout + out.stderr and SYNTHETIC[var] not in out.stdout + out.stderr


def test_config_error_is_not_masked_as_token_config() -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(_env("production", **{ISS: "x" * 300}))  # over 256 chars: config, exit 2
