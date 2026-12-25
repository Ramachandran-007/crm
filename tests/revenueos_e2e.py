"""Shared e2e helpers for the S01 black-box suite (QA-owned; imports no implementation code).

* ``Principals``: synthetic tokens minted at test time with the committed synthetic
  signing key (S01_SECURITY_TEST_LIST §3.2/§3.4): P_A1, P_A2 (two subs of T_A),
  P_A0 (T_A, no ``goal.create``), P_B1, P_S1 (suspended T_S), P_R1 (T_R) and an
  unknown-tenant principal (T_X). Tokens are never printed.
* ``seed_set_tenant_status``: H-SEC-4 through ``REVENUEOS_SEED_CMD`` (a subprocess;
  the owner DSN ``REVENUEOS_MIGRATION_DATABASE_URL`` is only inherited by that
  subprocess, test code never reads or opens it).
* ``raw_http``: a raw-socket HTTP/1.1 client for the framing cases httpx refuses to
  send (chunked bodies with a lying ``Content-Length``, early 413 while uploading).
* ``assert_one_error``: ERR + NOLEAK + the response validates as ``ErrorV1`` with
  exactly one code (Q-71 (Q-9): "one code per response"), ``Retry-After`` per D-03/Q-70 (Q-8) and
  ``Allow`` per Q-66 (ADR-Q7) (contract 0.3.1: present on 405 only).
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from security._assertions import ERR, NOLEAK
from security._tokens import default_claims, default_header, load_synthetic_signing_key, sign_eddsa

# Hook variables (requires_env groups)
MINT_ENV = (
    "REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE",
    "REVENUEOS_TOKEN_ISSUER",
    "REVENUEOS_TOKEN_AUDIENCE",
    "REVENUEOS_TOKEN_KID",
)
TENANT_A_B_ENV = ("REVENUEOS_TENANT_A_ID", "REVENUEOS_TENANT_B_ID")
TENANT_ALL_ENV = TENANT_A_B_ENV + ("REVENUEOS_TENANT_S_ID", "REVENUEOS_TENANT_R_ID")
SEED_ENV = ("REVENUEOS_SEED_CMD",)

# CAPABILITY_POLICY §4.1: goal.create is held by business_owner and enterprise_supervisor;
# security_compliance may read but not create, so it is the P_A0 role.
ROLE_CREATE = ["business_owner"]
ROLE_NO_CREATE = ["security_compliance"]

BODY_LIMIT = 64 * 1024  # D-21 / DEFAULT_MAX_BODY_BYTES


def env_uuid(name: str) -> str:
    return str(uuid.UUID((os.environ.get(name) or "").strip()))


# ---------------------------------------------------------------------------
# Principals
# ---------------------------------------------------------------------------
@dataclass
class Principals:
    tenant_a: str
    tenant_b: str
    tenant_s: str | None = None
    tenant_r: str | None = None
    _key: Any = field(default=None, repr=False)

    @classmethod
    def load(cls) -> "Principals":
        get = lambda n: env_uuid(n) if (os.environ.get(n) or "").strip() else None  # noqa: E731
        return cls(
            tenant_a=env_uuid("REVENUEOS_TENANT_A_ID"),
            tenant_b=env_uuid("REVENUEOS_TENANT_B_ID"),
            tenant_s=get("REVENUEOS_TENANT_S_ID"),
            tenant_r=get("REVENUEOS_TENANT_R_ID"),
            _key=load_synthetic_signing_key(),
        )

    def mint(
        self,
        tenant_id: str,
        sub: str,
        roles: list[str] | None = None,
        *,
        header: dict | None = None,
        drop: tuple[str, ...] = (),
        **claims: Any,
    ) -> str:
        c = default_claims(sub=sub, tenant_id=tenant_id, roles=ROLE_CREATE if roles is None else roles)
        c.update(claims)
        for k in drop:
            c.pop(k, None)
        return sign_eddsa(header or default_header(), c, self._key)

    # Named principals of S01_SECURITY_TEST_LIST §3.2 / HTTP_ERRORS.md §2.5
    @property
    def p_a1(self) -> str:
        return self.mint(self.tenant_a, "qa-principal-a1")

    @property
    def p_a2(self) -> str:
        return self.mint(self.tenant_a, "qa-principal-a2")

    @property
    def p_a0(self) -> str:
        return self.mint(self.tenant_a, "qa-principal-a0", ROLE_NO_CREATE)

    @property
    def p_b1(self) -> str:
        return self.mint(self.tenant_b, "qa-principal-b1")

    @property
    def p_s1(self) -> str:
        assert self.tenant_s, "REVENUEOS_TENANT_S_ID unset"
        return self.mint(self.tenant_s, "qa-principal-s1")

    @property
    def p_r1(self) -> str:
        assert self.tenant_r, "REVENUEOS_TENANT_R_ID unset"
        return self.mint(self.tenant_r, "qa-principal-r1")

    def unknown_tenant(self) -> str:
        """Correctly signed token for T_X, a fresh uuid4 that exists in no table."""
        return self.mint(str(uuid.uuid4()), "qa-principal-x1")

    def expired(self, tenant_id: str) -> str:
        now = int(time.time())
        return self.mint(tenant_id, "qa-principal-exp", iat=now - 3700, nbf=now - 3700, exp=now - 3600)


# ---------------------------------------------------------------------------
# Seed hook (H-SEC-4)
# ---------------------------------------------------------------------------
def seed_set_tenant_status(tenant_id: str, status: str) -> None:
    cmd = shlex.split(os.environ["REVENUEOS_SEED_CMD"]) + ["set-tenant-status", tenant_id, status]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=dict(os.environ))
    assert r.returncode == 0, f"seed set-tenant-status {status} failed rc={r.returncode}: {r.stderr[-800:]}"


# ---------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------
RAW_SENTINEL = "__QA_RAW_TOKEN__"


def dumps(body: Any) -> bytes:
    return json.dumps(body).encode()


def with_raw(body: dict, path: str, token: str) -> bytes:
    """Serialise ``body`` with the value at dotted ``path`` replaced by the RAW JSON text ``token``
    (e.g. ``1e2``, ``20000.0``, ``-0``): number forms that json.dumps cannot produce."""
    b = json.loads(json.dumps(body))
    *parents, leaf = path.split(".")
    node = b
    for p in parents:
        node = node[p]
    node[leaf] = RAW_SENTINEL
    text = json.dumps(b)
    assert text.count(f'"{RAW_SENTINEL}"') == 1
    return text.replace(f'"{RAW_SENTINEL}"', token).encode()


def padded(body: dict, size: int) -> bytes:
    """Compact JSON of ``body`` padded with ASCII spaces (valid JSON whitespace) to exactly ``size`` bytes."""
    raw = json.dumps(body, separators=(",", ":")).encode()
    assert len(raw) <= size, (len(raw), size)
    return raw + b" " * (size - len(raw))


# ---------------------------------------------------------------------------
# Raw-socket HTTP/1.1
# ---------------------------------------------------------------------------
@dataclass
class RawResponse:
    status_code: int
    headers: httpx.Headers
    content: bytes
    elapsed: float

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.content)


def _read_until(sock: socket.socket, buf: bytearray, marker: bytes, deadline: float) -> int:
    while True:
        i = buf.find(marker)
        if i >= 0:
            return i
        if time.monotonic() > deadline:
            raise TimeoutError("no complete HTTP response head")
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("connection closed before the response head")
        buf += chunk


def raw_http(
    base_url: str,
    method: str,
    path: str,
    headers: list[tuple[str, str]],
    body_parts: list[bytes] | None = None,
    *,
    chunked: bool = False,
    timeout: float = 15.0,
    pause_after_headers: float = 0.0,
) -> RawResponse:
    """Send one request on a fresh TCP connection and read the first response.

    ``chunked=True`` frames ``body_parts`` as HTTP/1.1 chunks (any Content-Length the caller put
    in ``headers`` is sent too, i.e. the smuggling-shaped "lying Content-Length" case). Write
    errors after the server answered early (413 while uploading) are tolerated: the response is
    still read. Connection: close is always sent.
    """
    u = urlsplit(base_url)
    assert u.scheme == "http", "raw_http supports plain http only (local API)"
    host, port = u.hostname or "127.0.0.1", u.port or 80
    start = time.monotonic()
    deadline = start + timeout
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        lines = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}", "Connection: close"]
        lines += [f"{k}: {v}" for k, v in headers]
        if chunked:
            lines.append("Transfer-Encoding: chunked")
        head = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
        try:
            sock.sendall(head)
            if pause_after_headers:
                time.sleep(pause_after_headers)
            for part in body_parts or []:
                if chunked:
                    sock.sendall(f"{len(part):x}\r\n".encode() + part + b"\r\n")
                else:
                    sock.sendall(part)
            if chunked:
                sock.sendall(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # the server answered (and closed) before the upload finished; read that answer
        buf = bytearray()
        end = _read_until(sock, buf, b"\r\n\r\n", deadline)
        head_lines = bytes(buf[:end]).decode("latin-1").split("\r\n")
        status = int(head_lines[0].split(" ", 2)[1])
        pairs = [h.split(":", 1) for h in head_lines[1:] if ":" in h]
        hdrs = httpx.Headers([(k.strip(), v.strip()) for k, v in pairs])
        rest = bytearray(buf[end + 4 :])
        if hdrs.get("transfer-encoding", "").lower() == "chunked":
            body = bytearray()
            while True:
                i = _read_until(sock, rest, b"\r\n", deadline)
                size = int(bytes(rest[:i]).split(b";")[0], 16)
                del rest[: i + 2]
                if size == 0:
                    break
                while len(rest) < size + 2:
                    chunk = sock.recv(65536)
                    if not chunk:
                        raise ConnectionError("truncated chunked response")
                    rest += chunk
                body += rest[:size]
                del rest[: size + 2]
            content = bytes(body)
        elif "content-length" in hdrs:
            n = int(hdrs["content-length"])
            while len(rest) < n:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                rest += chunk
            content = bytes(rest[:n])
        else:
            while time.monotonic() < deadline:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                rest += chunk
            content = bytes(rest)
        return RawResponse(status, hdrs, content, time.monotonic() - start)
    finally:
        try:
            sock.close()
        except OSError:
            pass


def auth(token: str | None) -> list[tuple[str, str]]:
    return [("Authorization", f"Bearer {token}")] if token else []


# ---------------------------------------------------------------------------
# Assertions
# ---------------------------------------------------------------------------
def assert_one_error(
    resp, status: int, code: str, *, secrets: tuple[str, ...] = (), allow: str | None = None
) -> dict:
    """Q-71 (Q-9): exactly one code per response. ERR + NOLEAK + ErrorV1 validation (+ Retry-After rule,
    + Allow rule: a 405 ``method_not_allowed`` carries ``Allow`` (equal to ``allow`` when given,
    compared as a method set); every other code carries none)."""
    import revenueos_contracts as rc

    data = ERR(resp, status, code)  # type: ignore[arg-type]
    NOLEAK(resp, secrets=secrets)  # type: ignore[arg-type]
    model = rc.ErrorV1.model_validate(data)
    assert getattr(model.code, "value", model.code) == code
    assert rc.http_status_for(code) == status
    if rc.requires_retry_after(code):
        ra = resp.headers.get("retry-after", "")
        assert ra.isdigit() and int(ra) >= 1, f"{code} requires Retry-After delta-seconds, got {ra!r}"
    else:
        assert "retry-after" not in {k.lower() for k in resp.headers}, f"{code} must not send Retry-After"
    if rc.requires_allow_header(code):
        got = resp.headers.get("allow")
        assert got, f"{code} requires an Allow header (Q-66 (ADR-Q7))"
        if allow is not None:
            norm = lambda v: {m.strip().upper() for m in v.split(",") if m.strip()}  # noqa: E731
            assert norm(got) == norm(allow), f"Allow: expected {allow!r}, got {got!r}"
    else:
        assert "allow" not in {k.lower() for k in resp.headers}, f"{code} must not send Allow"
    if status != 422:
        assert data.get("details") is None, f"{code}: details must be null, got {data.get('details')!r}"
    return data


def error_types(data: dict) -> list[str]:
    return [e["type"] for e in (data.get("details") or {}).get("errors", [])]


def error_locs(data: dict) -> list[tuple]:
    return [tuple(e["loc"]) for e in (data.get("details") or {}).get("errors", [])]
