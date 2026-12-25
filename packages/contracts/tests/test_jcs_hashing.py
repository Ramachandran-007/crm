"""RFC 8785 (JCS), strict parsing, request hash and request fingerprint (D-01, D-08).

Golden vectors in ``tests/vectors`` were produced by this package and checked
independently before being committed:
- canonical bytes compared byte-for-byte with a Node.js 22 JCS reference
  (``JSON.stringify`` + UTF-16 key sort, i.e. ECMAScript Number::toString);
- SHA-256 digests recomputed with coreutils ``sha256sum`` on the written bytes;
- the RFC 8785 §3.2.2 / §3.2.3 / Appendix B expected outputs match the RFC.

Contract-wide number rule (S01-ratified §8.2, contract 0.3.0): request bodies
and request hashes are integer-only. The RFC 8785 vectors that contain
fractional numbers (§3.2.2, Appendix B) therefore run through
``jcs_canonicalize(..., allow_fractional=True)`` and are parsed with plain
``json.loads``: they prove the serializer is RFC-conformant, not that such
bodies are accepted.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import struct
from pathlib import Path
from typing import Any

import pytest

from revenueos_contracts import (
    MAX_JSON_DEPTH,
    MAX_SAFE_INTEGER,
    CanonicalJsonError,
    CanonicalJsonReason,
    ErrorCode,
    canonical_json,
    canonical_request_hash,
    jcs_canonicalize,
    parse_json_strict,
    request_fingerprint,
)
from revenueos_contracts.jcs import _serialize_number

VECTORS = Path(__file__).parent / "vectors"
BS = chr(92)  # backslash; escapes are built at runtime so the source stays plain ASCII
R = CanonicalJsonReason


def _vec(name: str) -> bytes:
    return (VECTORS / name).read_bytes()


# ---- RFC 8785 golden vectors -----------------------------------------------------

DOCUMENT_VECTORS = [
    # (input file, expected canonical file, sha256 of expected bytes via `sha256sum`)
    ("rfc8785_3_2_3.input.json", "rfc8785_3_2_3.expected.json",
     "5e321556d22018a9656991a9e94f77ec175fa193e52a2429d312f8419ec8b08c"),
    ("s01_goal.input.json", "s01_goal.expected.json",
     "b2c3fbcc377cb00f07bdb5c7d404f3762ab7ce5799b171afdd151f8e3d077840"),
]
RFC_3_2_2_DIGEST = "2d5e01a318d0f0879ab568c4be289c8b1f64ef8921a53c6277d5e069978baacb"


@pytest.mark.parametrize(("src", "expected", "digest"), DOCUMENT_VECTORS, ids=lambda v: str(v)[:24])
def test_document_golden_vectors(src: str, expected: str, digest: str) -> None:
    body = parse_json_strict(_vec(src))
    assert jcs_canonicalize(body) == _vec(expected)
    assert canonical_request_hash(body) == digest


def test_rfc8785_3_2_2_vector_with_fractional_numbers() -> None:
    # Serializer conformance only: the input has fractional numbers, so the
    # strict parser and the request hash both refuse it.
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(_vec("rfc8785_3_2_2.input.json"))
    assert exc.value.reason is R.NON_INTEGER_NUMBER
    body = json.loads(_vec("rfc8785_3_2_2.input.json"))
    with pytest.raises(CanonicalJsonError) as exc:
        canonical_request_hash(body)
    assert exc.value.reason is R.NON_INTEGER_NUMBER
    canonical = jcs_canonicalize(body, allow_fractional=True)
    assert canonical == _vec("rfc8785_3_2_2.expected.json")
    assert hashlib.sha256(canonical).hexdigest() == RFC_3_2_2_DIGEST


def test_rfc8785_3_2_2_literal_output() -> None:
    # RFC 8785 §3.2.2 expected text, written with runtime-built escapes.
    expected = (
        '{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"' + chr(0x20AC) + "$" + BS + "u000f" + BS + "nA'B" + BS + '"'
        + BS * 4 + BS + '"/"}'
    )
    body = json.loads(_vec("rfc8785_3_2_2.input.json"))
    assert canonical_json(body, allow_fractional=True) == expected


def test_rfc8785_3_2_3_sorts_by_utf16_code_units() -> None:
    body = parse_json_strict(_vec("rfc8785_3_2_3.input.json"))
    keys = list(json.loads(jcs_canonicalize(body)))
    # U+1F600 (surrogate pair D83D DE00) sorts BEFORE U+FB33 in UTF-16, after it in code points.
    assert keys == ["\r", "1", chr(0x80), chr(0xF6), chr(0x20AC), chr(0x1F600), chr(0xFB33)]
    assert sorted(keys) != keys  # plain code-point order would be wrong


def _appendix_b() -> list[tuple[str, str]]:
    rows = _vec("rfc8785_appendix_b_numbers.txt").decode("ascii").split("\n")
    return [(r.split()[0], r.split()[1]) for r in rows if r.strip()]


@pytest.mark.parametrize(("bits", "expected"), _appendix_b())
def test_rfc8785_appendix_b_numbers(bits: str, expected: str) -> None:
    value = struct.unpack(">d", bytes.fromhex(bits))[0]
    assert _serialize_number(value) == expected
    assert canonical_json({"n": value}, allow_fractional=True) == '{"n":' + expected + "}"
    with pytest.raises(CanonicalJsonError):  # number rule: floats never reach a request hash
        canonical_request_hash({"n": value})


def test_number_serialization_matches_python_roundtrip() -> None:
    # Property: output is a valid JSON number that round-trips to the same double.
    rng = random.Random(8785)
    for _ in range(5_000):
        value = struct.unpack(">d", struct.pack(">Q", rng.getrandbits(64)))[0]
        if not math.isfinite(value):
            continue
        assert float(_serialize_number(value)) == value


@pytest.mark.parametrize(("value", "text"), [(1.0, "1"), (-0.0, "0"), (100.0, "100"), (1e21, "1e+21"),
                                             (1e-7, "1e-7"), (0.000001, "0.000001"), (5, "5"), (-5, "-5")])
def test_number_forms(value: float, text: str) -> None:
    assert canonical_json([value], allow_fractional=True) == "[" + text + "]"


def test_legacy_s00_vectors_still_hold_for_ascii_bodies() -> None:
    # For bodies with strings, ints, bools and null, JCS == the S00 json.dumps form.
    assert canonical_json({"b": 1, "a": chr(0xE9)}) == '{"a":"' + chr(0xE9) + '","b":1}'
    assert canonical_request_hash({"b": 1, "a": chr(0xE9)}) == (
        "aa58fba8483623bed37c1b02edfccbdd9a53123837c20bfa4cb4049993a2872e"
    )


# ---- request fingerprint (D-01) ---------------------------------------------------

S01_GOAL_HASH = "b2c3fbcc377cb00f07bdb5c7d404f3762ab7ce5799b171afdd151f8e3d077840"
# printf '%s' '{"body_hash":"<S01_GOAL_HASH>","method":"POST","route":"/v1/goals"}' | sha256sum
S01_GOAL_FINGERPRINT = "d621d9a03d6e115b4f363d0d669eec785c7fef0ea10617138bb959649980da43"


def test_request_fingerprint_golden_vector() -> None:
    body = parse_json_strict(_vec("s01_goal.input.json"))
    assert request_fingerprint("POST", "/v1/goals", body) == S01_GOAL_FINGERPRINT
    material = {"body_hash": S01_GOAL_HASH, "method": "POST", "route": "/v1/goals"}
    assert canonical_json(material) == (
        '{"body_hash":"' + S01_GOAL_HASH + '","method":"POST","route":"/v1/goals"}'
    )


def test_request_fingerprint_binds_method_route_and_body(valid_goal: dict[str, Any]) -> None:
    base = request_fingerprint("POST", "/v1/goals", valid_goal)
    assert request_fingerprint("PUT", "/v1/goals", valid_goal) != base
    # 0.4.0 (D-44, SR-72): a template with a parameter needs its path id.
    commands = "/v1/goals/{goal_id}/commands"
    goal = {"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"}
    assert request_fingerprint("POST", commands, valid_goal, goal) != base
    with pytest.raises(ValueError):
        request_fingerprint("POST", commands, valid_goal)
    changed = {**valid_goal, "intent": valid_goal["intent"] + "."}
    assert request_fingerprint("POST", "/v1/goals", changed) != base
    assert base != canonical_request_hash(valid_goal)


@pytest.mark.parametrize(
    ("method", "route"),
    [("post", "/v1/goals"), ("", "/v1/goals"), ("POST", "v1/goals"), ("POST", "/v1/goals?x=1"),
     ("POST", "/v1/goals/"), ("POST", "/v1//goals"), ("POST", "/v1/goals/{Goal-Id}"), ("POST", ""),
     ("POST", "/v1/" + "a" * 300), (None, "/v1/goals"), ("POST", None)],
)
def test_request_fingerprint_rejects_malformed_method_or_route(method: Any, route: Any) -> None:
    with pytest.raises(ValueError):
        request_fingerprint(method, route, {"a": 1})


# ---- hash properties ---------------------------------------------------------------

def _shuffled(value: Any, rng: random.Random) -> Any:
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _shuffled(v, rng) for k, v in items}
    if isinstance(value, list):
        return [_shuffled(v, rng) for v in value]
    return value


def test_key_order_independence(valid_goal: dict[str, Any]) -> None:
    expected = canonical_request_hash(valid_goal)
    rng = random.Random(1234)
    for _ in range(50):
        assert canonical_request_hash(_shuffled(valid_goal, rng)) == expected


def test_whitespace_in_raw_json_does_not_matter(valid_goal: dict[str, Any]) -> None:
    compact = parse_json_strict(json.dumps(valid_goal, separators=(",", ":")).encode())
    pretty = parse_json_strict(json.dumps(valid_goal, indent=4).encode())
    assert canonical_request_hash(compact) == canonical_request_hash(pretty)


def test_escaped_and_literal_text_hash_identically() -> None:
    literal = parse_json_strict(('{"k":"' + chr(0xE9) + '"}').encode("utf-8"))
    escaped = parse_json_strict(('{"k":"' + BS + 'u00e9"}').encode("ascii"))
    assert canonical_request_hash(literal) == canonical_request_hash(escaped)


def test_no_unicode_normalization() -> None:
    nfc = {"k": chr(0xE9)}
    nfd = {"k": "e" + chr(0x301)}
    assert canonical_request_hash(nfc) != canonical_request_hash(nfd)


def test_hash_is_deterministic_and_hex(valid_goal: dict[str, Any]) -> None:
    digests = {canonical_request_hash(valid_goal) for _ in range(10)}
    assert len(digests) == 1
    (digest,) = digests
    assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.__setitem__("intent", d["intent"] + " "),
        lambda d: d["execution"].__setitem__("max_research_sources", 101),
        lambda d: d["execution"].__setitem__("deadline", "2026-12-31T13:00:00+00:00"),
        lambda d: d["target"].__setitem__("region", "TAMIL NADU, INDIA"),
        lambda d: d.__setitem__("extra", None),
        lambda d: d["success"].__setitem__("verified_meetings", "5"),
    ],
)
def test_any_body_change_changes_hash(valid_goal: dict[str, Any], mutate: Any) -> None:
    before = canonical_request_hash(valid_goal)
    mutate(valid_goal)
    assert canonical_request_hash(valid_goal) != before


def test_rfc8785_would_collapse_5_0_and_5() -> None:
    # The hazard the number rule closes: RFC 8785 serializes 5.0 and 5 alike.
    assert canonical_json({"v": 5.0}, allow_fractional=True) == canonical_json({"v": 5})


def test_types_do_not_collide() -> None:
    hashes = {canonical_request_hash({"v": v}) for v in (1, "1", "1.5", False, 0, None, [], {})}
    assert len(hashes) == 8


def test_list_order_is_significant() -> None:
    assert canonical_request_hash({"a": [1, 2]}) != canonical_request_hash({"a": [2, 1]})


@pytest.mark.parametrize("bad", [[1, 2], "string", None, 5])
def test_hash_rejects_non_object(bad: Any) -> None:
    with pytest.raises(TypeError):
        canonical_request_hash(bad)


# ---- canonicalization rejects non-I-JSON values (dict input) ---------------------

@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ({"x": float("nan")}, R.NON_FINITE_NUMBER),
        ({"x": float("inf")}, R.NON_FINITE_NUMBER),
        ({"x": float("-inf")}, R.NON_FINITE_NUMBER),
        ({"x": MAX_SAFE_INTEGER + 1}, R.INTEGER_OUT_OF_RANGE),
        ({"x": -MAX_SAFE_INTEGER - 1}, R.INTEGER_OUT_OF_RANGE),
        ({"x": chr(0xD800)}, R.LONE_SURROGATE),
        ({chr(0xDFFF): 1}, R.LONE_SURROGATE),
        ({"x": [chr(0xDBFF)]}, R.LONE_SURROGATE),
        ({"x": (1, 2)}, R.UNSUPPORTED_TYPE),
        ({"x": {1, 2}}, R.UNSUPPORTED_TYPE),
        ({"x": b"bytes"}, R.UNSUPPORTED_TYPE),
        ({1: "x"}, R.NON_STRING_KEY),
    ],
)
def test_canonicalize_rejects(value: dict[Any, Any], reason: CanonicalJsonReason) -> None:
    with pytest.raises(CanonicalJsonError) as exc:
        canonical_request_hash(value)
    assert exc.value.reason is reason
    assert exc.value.error_code is ErrorCode.VALIDATION_FAILED
    assert isinstance(exc.value, ValueError)


def test_canonicalize_accepts_extreme_safe_integers() -> None:
    assert canonical_json({"x": MAX_SAFE_INTEGER, "y": -MAX_SAFE_INTEGER}) == (
        '{"x":9007199254740991,"y":-9007199254740991}'
    )


def _nested(depth: int) -> Any:
    value: Any = {}
    for _ in range(depth - 1):
        value = {"a": value}
    return value


def test_canonicalize_depth_limit() -> None:
    canonical_json(_nested(MAX_JSON_DEPTH))
    with pytest.raises(CanonicalJsonError) as exc:
        canonical_json(_nested(MAX_JSON_DEPTH + 1))
    assert exc.value.reason is R.TOO_DEEP


# ---- parse_json_strict -------------------------------------------------------------

def test_parse_returns_object(valid_goal: dict[str, Any]) -> None:
    assert parse_json_strict(json.dumps(valid_goal).encode()) == valid_goal
    assert parse_json_strict(bytearray(b'{"a":1}')) == {"a": 1}
    assert parse_json_strict(memoryview(b' {"a":[1,"2.5",null,true]}\n')) == {"a": [1, "2.5", None, True]}


def test_parse_accepts_escaped_surrogate_pair() -> None:
    raw = ('{"e":"' + BS + "ud83d" + BS + 'ude00"}').encode("ascii")
    assert parse_json_strict(raw) == {"e": chr(0x1F600)}


STRICT_REJECTIONS: list[tuple[str, bytes, CanonicalJsonReason]] = [
    ("duplicate-key", b'{"intent":"A","intent":"B"}', R.DUPLICATE_KEY),
    ("duplicate-key-nested", b'{"a":{"x":1,"x":1}}', R.DUPLICATE_KEY),
    ("duplicate-key-in-array", b'{"a":[{"x":1,"x":2}]}', R.DUPLICATE_KEY),
    ("duplicate-key-via-escape", b'{"a":1,"' + BS.encode() + b'u0061":2}', R.DUPLICATE_KEY),
    ("escaped-lone-high-surrogate", b'{"intent":"' + BS.encode() + b'ud800"}', R.LONE_SURROGATE),
    ("escaped-lone-low-surrogate", b'{"intent":"x' + BS.encode() + b'udc00y"}', R.LONE_SURROGATE),
    ("escaped-reversed-pair", b'{"i":"' + BS.encode() + b"ude00" + BS.encode() + b'ud83d"}',
     R.LONE_SURROGATE),
    ("escaped-surrogate-in-key", b'{"' + BS.encode() + b'ud800":1}', R.LONE_SURROGATE),
    ("escaped-surrogate-in-array", b'{"a":["' + BS.encode() + b'udbff"]}', R.LONE_SURROGATE),
    ("utf8-encoded-surrogate", b'{"intent":"\xed\xa0\x80"}', R.INVALID_UTF8),
    ("invalid-utf8", b'{"intent":"\xff"}', R.INVALID_UTF8),
    ("overlong-utf8", b'{"intent":"\xc0\xaf"}', R.INVALID_UTF8),
    ("bom", b'\xef\xbb\xbf{"a":1}', R.BYTE_ORDER_MARK),
    ("NaN", b'{"x":NaN}', R.NON_FINITE_NUMBER),
    ("Infinity", b'{"x":Infinity}', R.NON_FINITE_NUMBER),
    ("-Infinity", b'{"x":-Infinity}', R.NON_FINITE_NUMBER),
    ("overflow-exponent", b'{"x":1e400}', R.NON_INTEGER_NUMBER),
    ("neg-overflow-exponent", b'{"x":-1e400}', R.NON_INTEGER_NUMBER),
    ("int-2^53", b'{"x":9007199254740992}', R.INTEGER_OUT_OF_RANGE),
    ("int-neg-2^53", b'{"x":-9007199254740992}', R.INTEGER_OUT_OF_RANGE),
    ("int-huge", b'{"x":' + b"9" * 5000 + b"}", R.INTEGER_OUT_OF_RANGE),
    ("array-top-level", b"[1,2]", R.NOT_AN_OBJECT),
    ("string-top-level", b'"x"', R.NOT_AN_OBJECT),
    ("number-top-level", b"1", R.NOT_AN_OBJECT),
    ("null-top-level", b"null", R.NOT_AN_OBJECT),
    ("empty", b"", R.INVALID_JSON),
    ("truncated", b'{"a":', R.INVALID_JSON),
    ("trailing-garbage", b'{"a":1} x', R.INVALID_JSON),
    ("two-documents", b'{"a":1}{"b":2}', R.INVALID_JSON),
    ("single-quotes", b"{'a':1}", R.INVALID_JSON),
    ("trailing-comma", b'{"a":1,}', R.INVALID_JSON),
    ("raw-control-char", b'{"a":"x\x01y"}', R.INVALID_JSON),
    ("leading-zero", b'{"a":01}', R.INVALID_JSON),
    ("depth-33-objects", b'{"a":' * 32 + b"{}" + b"}" * 32, R.TOO_DEEP),
    ("depth-33-arrays", b'{"a":' + b"[" * 32 + b"]" * 32 + b"}", R.TOO_DEEP),
    ("depth-100k-unclosed", b"[" * 100_000, R.TOO_DEEP),
    ("depth-100k-objects", b'{"a":' * 100_000, R.TOO_DEEP),
]


@pytest.mark.parametrize(("raw", "reason"), [(r, c) for _, r, c in STRICT_REJECTIONS],
                         ids=[n for n, _, _ in STRICT_REJECTIONS])
def test_parse_json_strict_rejects(raw: bytes, reason: CanonicalJsonReason) -> None:
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw)
    assert exc.value.reason is reason
    assert exc.value.error_code is ErrorCode.VALIDATION_FAILED


def test_depth_32_is_accepted() -> None:
    raw = b'{"a":' * 31 + b"{}" + b"}" * 31  # 32 nested objects
    parse_json_strict(raw)
    raw = b'{"a":' + b"[" * 31 + b"]" * 31 + b"}"  # object + 31 arrays = 32
    parse_json_strict(raw)


def test_brackets_inside_strings_do_not_count_toward_depth() -> None:
    raw = b'{"a":"' + b"[{" * 100 + b'","b":"' + BS.encode() + b'"[[["}'
    assert parse_json_strict(raw)["a"] == "[{" * 100


@pytest.mark.parametrize("raw", ['{"a":1}', None, 42, ["x"]])
def test_parse_requires_bytes(raw: Any) -> None:
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw)
    assert exc.value.reason is R.NOT_BYTES


def test_parse_error_messages_never_echo_input() -> None:
    canary = "SECRET-CANARY-7731"
    payloads = [
        ('{"' + canary + '":1,"' + canary + '":2}').encode(),
        ('{"x":"' + canary + BS + 'ud800"}').encode(),
        ('{"' + canary + '":NaN}').encode(),
        ('{"' + canary + '": ').encode(),
        ('["' + canary + '"]').encode(),
    ]
    for raw in payloads:
        with pytest.raises(CanonicalJsonError) as exc:
            parse_json_strict(raw)
        assert canary not in str(exc.value)
        assert canary not in repr(exc.value.args)
        assert exc.value.__cause__ is None


def test_lone_surrogate_body_never_reaches_hash_as_5xx() -> None:
    # REV-09: previously the body parsed, validated, then hashing raised UnicodeEncodeError.
    raw = ('{"intent":"' + BS + 'ud800"}').encode()
    with pytest.raises(CanonicalJsonError):
        parse_json_strict(raw)


# ---- contract-wide number rule (S01-ratified §8.2, contract 0.3.0) ----------------

NUMBER_RULE_REJECTIONS: list[tuple[str, bytes, CanonicalJsonReason]] = [
    ("1.0", b'{"x":1.0}', R.NON_INTEGER_NUMBER),
    ("0.0", b'{"x":0.0}', R.NON_INTEGER_NUMBER),
    ("-0.0", b'{"x":-0.0}', R.NON_INTEGER_NUMBER),
    ("5.0", b'{"x":5.0}', R.NON_INTEGER_NUMBER),
    ("1.5", b'{"x":1.5}', R.NON_INTEGER_NUMBER),
    ("0.1", b'{"x":0.1}', R.NON_INTEGER_NUMBER),
    ("20000.00", b'{"x":20000.00}', R.NON_INTEGER_NUMBER),
    ("1e2", b'{"x":1e2}', R.NON_INTEGER_NUMBER),
    ("1E2", b'{"x":1E2}', R.NON_INTEGER_NUMBER),
    ("1E0", b'{"x":1E0}', R.NON_INTEGER_NUMBER),
    ("1e0", b'{"x":1e0}', R.NON_INTEGER_NUMBER),
    ("1e+2", b'{"x":1e+2}', R.NON_INTEGER_NUMBER),
    ("1e-0", b'{"x":1e-0}', R.NON_INTEGER_NUMBER),
    ("0e0", b'{"x":0e0}', R.NON_INTEGER_NUMBER),
    ("-1.5e3", b'{"x":-1.5e3}', R.NON_INTEGER_NUMBER),
    ("2E-3", b'{"x":2E-3}', R.NON_INTEGER_NUMBER),
    ("1e400", b'{"x":1e400}', R.NON_INTEGER_NUMBER),
    ("in-array", b'{"x":[1,2,3.0]}', R.NON_INTEGER_NUMBER),
    ("nested", b'{"a":{"b":[{"c":1e1}]}}', R.NON_INTEGER_NUMBER),
    ("amount-float", b'{"execution":{"max_model_spend_minor":20000.0}}', R.NON_INTEGER_NUMBER),
    ("-0", b'{"x":-0}', R.NEGATIVE_ZERO),
    ("-0-in-array", b'{"x":[0,-0]}', R.NEGATIVE_ZERO),
    ("-0-nested", b'{"a":{"b":-0}}', R.NEGATIVE_ZERO),
    ("2^53", b'{"x":9007199254740992}', R.INTEGER_OUT_OF_RANGE),
    ("-2^53", b'{"x":-9007199254740992}', R.INTEGER_OUT_OF_RANGE),
]


@pytest.mark.parametrize(("raw", "reason"), [(r, c) for _, r, c in NUMBER_RULE_REJECTIONS],
                         ids=[n for n, _, _ in NUMBER_RULE_REJECTIONS])
def test_number_rule_rejects(raw: bytes, reason: CanonicalJsonReason) -> None:
    with pytest.raises(CanonicalJsonError) as exc:
        parse_json_strict(raw)
    assert exc.value.reason is reason
    assert exc.value.error_code is ErrorCode.VALIDATION_FAILED
    assert exc.value.__cause__ is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b'{"x":0}', 0),
        (b'{"x":-1}', -1),
        (b'{"x":10}', 10),
        (b'{"x":9007199254740991}', MAX_SAFE_INTEGER),
        (b'{"x":-9007199254740991}', -MAX_SAFE_INTEGER),
        (b'{"x":"1.5"}', "1.5"),  # fractional values travel as decimal strings
        (b'{"x":"1e2"}', "1e2"),  # string content is not a number token
        (b'{"x":"-0"}', "-0"),
    ],
)
def test_number_rule_accepts_integers_and_strings(raw: bytes, expected: Any) -> None:
    value = parse_json_strict(raw)["x"]
    assert value == expected and type(value) is type(expected)


def test_number_rule_reasons_are_stable() -> None:
    assert R.NON_INTEGER_NUMBER.value == "json_non_integer_number"
    assert R.NEGATIVE_ZERO.value == "json_negative_zero"
    assert R.INTEGER_OUT_OF_RANGE.value == "json_integer_out_of_range"


def _no_floats(value: Any) -> bool:
    if isinstance(value, float):
        return False
    if isinstance(value, dict):
        return all(_no_floats(v) for v in value.values())
    if isinstance(value, list):
        return all(_no_floats(v) for v in value)
    return True


def test_parse_json_strict_never_returns_a_float(valid_goal: dict[str, Any]) -> None:
    rng = random.Random(53)
    for _ in range(200):
        n = rng.randint(-MAX_SAFE_INTEGER, MAX_SAFE_INTEGER)
        raw = ('{"a":[' + str(n) + ',{"b":' + str(abs(n)) + '}]}').encode()
        assert _no_floats(parse_json_strict(raw))
    assert _no_floats(parse_json_strict(json.dumps(valid_goal).encode()))


def test_hook_sees_raw_token_not_parsed_float() -> None:
    # 1e400 parses to inf and 1.0 to 1; both must be refused by their TEXT, so
    # the reason is the lexical one, not "non-finite" or nothing at all.
    for raw in (b'{"x":1e400}', b'{"x":1.0}', b'{"x":100E-2}'):
        with pytest.raises(CanonicalJsonError) as exc:
            parse_json_strict(raw)
        assert exc.value.reason is R.NON_INTEGER_NUMBER


def test_5_0_and_5_cannot_share_a_fingerprint(valid_goal: dict[str, Any]) -> None:
    """Proof for the owner ruling: the RFC 8785 collapse of 5.0 -> 5 cannot
    create a fingerprint collision, because 5.0 is rejected before hashing."""
    as_int = json.dumps(valid_goal).encode()
    assert b'"max_model_spend_minor": 20000,' in as_int
    as_float = as_int.replace(b'"max_model_spend_minor": 20000,', b'"max_model_spend_minor": 20000.0,')
    as_exp = as_int.replace(b'"max_model_spend_minor": 20000,', b'"max_model_spend_minor": 2e4,')
    fingerprint = request_fingerprint("POST", "/v1/goals", parse_json_strict(as_int))
    assert len(fingerprint) == 64
    for raw in (as_float, as_exp):
        with pytest.raises(CanonicalJsonError) as exc:
            parse_json_strict(raw)  # step parse_canonical: 422 before the idempotency lookup
        assert exc.value.reason is R.NON_INTEGER_NUMBER
    # Defence in depth: a float that bypassed parse_json_strict cannot be hashed either.
    bypass = json.loads(as_float)
    assert bypass["execution"]["max_model_spend_minor"] == 20000.0
    with pytest.raises(CanonicalJsonError) as exc:
        request_fingerprint("POST", "/v1/goals", bypass)
    assert exc.value.reason is R.NON_INTEGER_NUMBER
    with pytest.raises(CanonicalJsonError):
        canonical_request_hash(bypass)


@pytest.mark.parametrize("value", [5.0, 0.0, -0.0, 1.5, 1e300, [1, 2.0], {"n": {"m": 0.5}}])
def test_hash_and_canonicalize_refuse_floats_by_default(value: Any) -> None:
    for func in (lambda: canonical_request_hash({"v": value}), lambda: jcs_canonicalize({"v": value}),
                 lambda: canonical_json({"v": value})):
        with pytest.raises(CanonicalJsonError) as exc:
            func()
        assert exc.value.reason is R.NON_INTEGER_NUMBER


def test_number_rule_error_messages_never_echo_input() -> None:
    canary = b"77314159"
    for raw in (b'{"x":' + canary + b'.5}', b'{"x":' + canary + b'e1}', b'{"x":-0,"y":' + canary + b"}"):
        with pytest.raises(CanonicalJsonError) as exc:
            parse_json_strict(raw)
        assert canary.decode() not in str(exc.value)
