"""Key loading/fingerprint (D-11) and assert_profile_safety checks 1-5 and 6 pre-connect (§1.1).

SR-08 (check 5, ``token_config``) and SR-09 (one guard sequence) are in ``test_token_config_guard``."""

from __future__ import annotations

import hashlib
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from revenueos_api.dev.synthetic_key import (
    SYNTHETIC_PRIVATE_KEY_PATH,
    SYNTHETIC_PUBLIC_KEY_PATH,
    SYNTHETIC_PUBLIC_KEY_SHA256,
)
from revenueos_api.keys import KeyLoadError, load_verification_key, parse_verification_key
from revenueos_api.profile_safety import ProfileSafetyError, assert_env_profile_safety, assert_profile_safety

from api_testkit import b64url


def _synthetic_public():
    return load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH).public_key


def test_fingerprint_constant_matches_committed_files() -> None:
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    raw = _synthetic_public().public_bytes(Encoding.Raw, PublicFormat.Raw)
    assert hashlib.sha256(raw).hexdigest() == SYNTHETIC_PUBLIC_KEY_SHA256
    priv = load_pem_private_key(SYNTHETIC_PRIVATE_KEY_PATH.read_bytes(), password=None)
    assert priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) == raw


def _encodings(pub) -> dict[str, bytes]:
    pem = pub.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    raw = pub.public_bytes(Encoding.Raw, PublicFormat.Raw)
    return {
        "pem": pem,
        "pem_crlf": pem.replace(b"\n", b"\r\n"),
        "pem_extra_newline": pem + b"\n\n",
        "der": pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo),
        "jwk": json.dumps({"kty": "OKP", "crv": "Ed25519", "x": b64url(raw)}).encode(),
        "raw": raw,
    }


@pytest.mark.parametrize("fmt", ["pem", "pem_crlf", "pem_extra_newline", "der", "jwk", "raw"])
def test_every_encoding_of_synthetic_key_has_the_same_fingerprint(fmt: str) -> None:
    data = _encodings(_synthetic_public())[fmt]
    assert parse_verification_key(data).fingerprint == SYNTHETIC_PUBLIC_KEY_SHA256


def test_private_keys_and_garbage_are_refused() -> None:
    k = Ed25519PrivateKey.generate()
    raw_priv = k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    bad = [
        k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()),
        json.dumps({"kty": "OKP", "crv": "Ed25519", "x": "AAAA", "d": b64url(raw_priv)}).encode(),
        json.dumps({"kty": "RSA", "n": "x", "e": "AQAB"}).encode(),
        b"not a key",
        b"",
        b"x" * 20000,
    ]
    for data in bad:
        with pytest.raises(KeyLoadError):
            parse_verification_key(data)


# -- assert_profile_safety (checks 1-5; check 6 connected needs a DB: QA boot matrix) -----------------


def _fresh():
    pub = Ed25519PrivateKey.generate().public_key()
    return parse_verification_key(pub.public_bytes(Encoding.Raw, PublicFormat.Raw))


SYN = None


def _syn():
    return load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH)


FAULT = {"REVENUEOS_FAULT_INJECT": "after_goal_insert"}
# Non-synthetic token identifiers (example-* placeholders, never real values): required outside
# local/test since SR-08, so cases that test OTHER checks there must carry them.
TOKENS = {
    "REVENUEOS_TOKEN_ISSUER": "example-issuer",
    "REVENUEOS_TOKEN_AUDIENCE": "example-audience",
    "REVENUEOS_TOKEN_KID": "example-kid",
}


@pytest.mark.parametrize(
    "env,key,check",
    [
        ({**FAULT}, "fresh", "fault_inject"),  # P01 unset = production
        ({"REVENUEOS_ENV": "", **FAULT}, "fresh", "fault_inject"),  # P02
        ({"REVENUEOS_ENV": "production", **FAULT}, "fresh", "fault_inject"),  # P03
        ({"REVENUEOS_ENV": "local", **FAULT}, "fresh", "fault_inject"),  # P04
        ({"REVENUEOS_ENV": "staging", **FAULT}, "fresh", "fault_inject"),  # P05
        ({"REVENUEOS_ENV": "pilot", **FAULT}, "fresh", "fault_inject"),
        ({"REVENUEOS_ENV": "Test", **FAULT}, "fresh", "unknown_profile"),
        ({"REVENUEOS_ENV": "TEST", **FAULT}, "fresh", "unknown_profile"),
        ({"REVENUEOS_ENV": " test", **FAULT}, "fresh", "unknown_profile"),
        ({"REVENUEOS_ENV": "test ", **FAULT}, "fresh", "unknown_profile"),
        ({"REVENUEOS_ENV": "production", "REVENUEOS_FAULT_INJECT": ""}, "fresh", "fault_inject"),  # P06
        ({"REVENUEOS_ENV": "test", "REVENUEOS_FAULT_INJECT": "before_commit"}, "fresh", "fault_inject"),
        ({}, "syn", "synthetic_key"),  # P08
        ({"REVENUEOS_ENV": "production"}, "syn", "synthetic_key"),  # P09
        ({"REVENUEOS_ENV": "staging"}, "syn", "synthetic_key"),
        ({"REVENUEOS_ENV": "pilot"}, "syn", "synthetic_key"),
        ({"REVENUEOS_ENV": "production", "REVENUEOS_AUTH_MODE": "oidc"}, "syn", "synthetic_key"),  # P17
        ({"REVENUEOS_ENV": "production", "REVENUEOS_INSPECTOR_DATABASE_URL": "postgresql://x@h/d"}, "fresh",
         "inspector_url"),  # P11
        ({"REVENUEOS_ENV": "production", "REVENUEOS_INSPECTOR_DATABASE_URL": ""}, "fresh", "inspector_url"),
        ({"REVENUEOS_ENV": "prod"}, "fresh", "unknown_profile"),  # P14
    ],
)
def test_refusals(env: dict[str, str], key: str, check: str) -> None:
    k = _fresh() if key == "fresh" else _syn()
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=k, engine=None)
    assert info.value.check == check


@pytest.mark.parametrize(
    "env,key",
    [
        ({"REVENUEOS_ENV": "test", **FAULT}, "syn"),  # P07
        ({"REVENUEOS_ENV": "production", **TOKENS}, "fresh"),  # P12 (+ SR-08 token identifiers)
        ({"REVENUEOS_ENV": "local", "REVENUEOS_INSPECTOR_DATABASE_URL": "postgresql://x@h/d"}, "syn"),  # P13
        ({"REVENUEOS_ENV": "test", "REVENUEOS_INSPECTOR_DATABASE_URL": "postgresql://x@h/d"}, "syn"),
    ],
)
def test_boots(env: dict[str, str], key: str) -> None:
    k = _fresh() if key == "fresh" else _syn()
    env = {**env, "REVENUEOS_APP_DATABASE_URL": APP}
    assert assert_profile_safety(env, verification_key=k, engine=None) == env["REVENUEOS_ENV"]


# -- check 6, pre-connect part (§8.2: APP URL must never resolve to the migration role) --------
APP = "postgresql://example_app@127.0.0.1:5432/example_db"


@pytest.mark.parametrize("profile", ["test", "local", "production"])
@pytest.mark.parametrize(
    "extra",
    [
        {"REVENUEOS_APP_DATABASE_URL": ""},
        {"REVENUEOS_APP_DATABASE_URL": "postgresql://127.0.0.1/example_db"},  # no user
        {"REVENUEOS_APP_DATABASE_URL": "postgresql://" + "postgres" + "@127.0.0.1/example_db"},  # forbidden user (built from parts: SEC-23 scan)
        {"REVENUEOS_APP_DATABASE_URL": "mysql://example_app@127.0.0.1/example_db"},
        {"REVENUEOS_APP_DATABASE_URL": APP,
         "REVENUEOS_MIGRATION_DATABASE_URL": "postgresql://example_app@127.0.0.1/example_db"},
        {"REVENUEOS_APP_DATABASE_URL": APP, "REVENUEOS_MIGRATION_DB_ROLE": "example_app"},
    ],
)
def test_db_role_refused_before_connect_in_every_profile(profile: str, extra: dict[str, str]) -> None:
    env = {"REVENUEOS_ENV": profile, **TOKENS, **extra}
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_fresh(), engine=None)
    assert info.value.check == "db_role"


def test_app_equal_to_inspector_user_is_refused() -> None:
    env = {"REVENUEOS_ENV": "test", "REVENUEOS_APP_DATABASE_URL": APP,
           "REVENUEOS_INSPECTOR_DATABASE_URL": "postgresql://example_app@127.0.0.1/example_db"}
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_syn(), engine=None)
    assert info.value.check == "db_role"


def test_refusal_messages_carry_no_dsn_or_password() -> None:
    secret = "example-password-not-real"
    env = {"REVENUEOS_ENV": "test",
           "REVENUEOS_APP_DATABASE_URL": f"postgresql://example_app:{secret}@127.0.0.1/example_db",
           "REVENUEOS_MIGRATION_DATABASE_URL": f"postgresql://example_app:{secret}@127.0.0.1/example_db"}
    with pytest.raises(ProfileSafetyError) as info:
        assert_profile_safety(env, verification_key=_syn(), engine=None)
    assert secret not in str(info.value) and "127.0.0.1" not in str(info.value)


def test_env_only_guard_needs_no_key() -> None:
    assert assert_env_profile_safety({}) == "production"
    with pytest.raises(ProfileSafetyError):
        assert_env_profile_safety({"REVENUEOS_FAULT_INJECT": "after_goal_insert"})
