"""Start the API with the project's own run command (H-SEC-1) for boot-matrix and egress rows.

QA-owned; imports no implementation code. The API is a separate OS process started from
``REVENUEOS_API_RUN_CMD`` (split with shlex, no shell) with a **clean** environment that
contains only:

  * ``PATH``, ``HOME``, ``LANG`` (process basics);
  * ``REVENUEOS_API_HOST=127.0.0.1`` and ``REVENUEOS_API_PORT=<free port>`` (H-SEC-1);
  * the variables the case lists (``REVENUEOS_ENV``, DSNs, key file, fault flag ...);
  * the verification-key variable: its NAME is ``REVENUEOS_API_KEY_FILE_VAR`` (backend-defined,
    default ``REVENUEOS_TOKEN_PUBLIC_KEY_FILE``), its value a key file path;
  * the token settings, when set in the test environment: ``REVENUEOS_TOKEN_ISSUER``,
    ``_AUDIENCE``, ``_KID``, ``_SKEW_SECONDS``, ``_MAX_LIFETIME_SECONDS``;
  * any extra names listed (comma separated) in ``REVENUEOS_API_BOOT_PASSTHROUGH``
    (e.g. ``REVENUEOS_LOG_LEVEL,UV_CACHE_DIR``) copied from the test environment.

Never passed unless a case asks for it: the inspector DSN, the migration DSN, the fault flag,
the synthetic PRIVATE signing key, tokens. stdout/stderr go to temp files that the test reads;
they are never printed whole (they could hold a DSN if the API misbehaved).
"""

from __future__ import annotations

import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

sys.path.append(str(Path(__file__).resolve().parents[2] / "infra" / "local"))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)

RUN_ENV = ("REVENUEOS_API_RUN_CMD", "REVENUEOS_APP_DATABASE_URL", "REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE")
TOKEN_SETTINGS = (
    "REVENUEOS_TOKEN_ISSUER",
    "REVENUEOS_TOKEN_AUDIENCE",
    "REVENUEOS_TOKEN_KID",
    "REVENUEOS_TOKEN_SKEW_SECONDS",
    "REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS",
)
# H-SEC-1 check names, in the order the API runs them (SR-08 added ``token_config``, §8.4; the §8.5
# "tzdata" ruling added ``spend_window_tz``, every profile).
CHECK_NAMES = (
    "unknown_profile", "inspector_url", "relay_or_purge_url", "fault_inject", "synthetic_key", "token_config", "spend_window_tz",
    "db_role",
)
UNSET = object()  # marker: make sure a variable is absent


def synthetic_public_key():
    """Public half of the committed synthetic signing key (REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE)."""
    from ._tokens import load_synthetic_signing_key

    return load_synthetic_signing_key().public_key()


def public_pem(pub, *, crlf: bool = False, extra_newline: bool = False) -> bytes:
    from cryptography.hazmat.primitives import serialization

    out = pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    if crlf:
        out = out.replace(b"\n", b"\r\n")
    if extra_newline:
        out += b"\n"
    return out


def key_file_var() -> str:
    return (os.environ.get("REVENUEOS_API_KEY_FILE_VAR") or "REVENUEOS_TOKEN_PUBLIC_KEY_FILE").strip()


def port_accepts(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except OSError:
            return False


def boot_env(port: int, case_env: dict) -> dict[str, str]:
    env: dict[str, str] = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    for k in TOKEN_SETTINGS:
        if os.environ.get(k):
            env[k] = os.environ[k]
    for k in (os.environ.get("REVENUEOS_API_BOOT_PASSTHROUGH") or "").split(","):
        k = k.strip()
        if k and k in os.environ:
            env[k] = os.environ[k]
    env["REVENUEOS_API_HOST"] = "127.0.0.1"
    env["REVENUEOS_API_PORT"] = str(port)
    for k, v in case_env.items():
        if v is UNSET:
            env.pop(k, None)
        else:
            env[k] = str(v)
    return env


@dataclass
class Outcome:
    booted: bool
    returncode: int | None
    port_ever_accepted: bool
    stdout: str
    stderr: str
    elapsed: float
    pid: int | None = None

    def refused_checks(self) -> list[str]:
        """Every ``profile_safety_refused:<check>`` line on stderr (H-SEC-1 says exactly one)."""
        return re.findall(r"^profile_safety_refused:([a-z_]*)", self.stderr, re.M)


class ApiProcess:
    """Context manager: start the run command, wait for boot or exit, always kill the group."""

    def __init__(self, case_env: dict, *, port: int | None = None, timeout: float = 20.0):
        self.port = port or free_test_ports(1)[0]
        self.env = boot_env(self.port, case_env)
        self.timeout = timeout
        self._dir = tempfile.TemporaryDirectory(prefix="qa-api-")
        self.proc: subprocess.Popen | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> "ApiProcess":
        d = Path(self._dir.name)
        self._out, self._err = open(d / "stdout", "wb"), open(d / "stderr", "wb")
        self.proc = subprocess.Popen(
            shlex.split(os.environ["REVENUEOS_API_RUN_CMD"]),
            env=self.env,
            stdout=self._out,
            stderr=self._err,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        return self

    def wait(self) -> Outcome:
        """Poll every 100 ms: boot = /health/live 200; refusal = process exit. Records whether the
        port EVER accepted a TCP connection (it must not, for a refusal)."""
        assert self.proc is not None
        start = time.monotonic()
        accepted = False
        booted = False
        while time.monotonic() - start < self.timeout:
            if self.proc.poll() is not None:
                break
            if port_accepts(self.port):
                accepted = True
                try:
                    if httpx.get(f"{self.url}/health/live", timeout=1.0).status_code == 200:
                        booted = True
                        break
                except httpx.HTTPError:
                    pass
            time.sleep(0.1)
        return Outcome(
            booted=booted,
            returncode=self.proc.poll(),
            port_ever_accepted=accepted,
            stdout=self.read("stdout"),
            stderr=self.read("stderr"),
            elapsed=time.monotonic() - start,
            pid=self.proc.pid,
        )

    def read(self, name: str) -> str:
        for fh in (self._out, self._err):
            fh.flush()
        return (Path(self._dir.name) / name).read_text(errors="replace")

    def __exit__(self, *exc) -> None:
        if self.proc and self.proc.poll() is None:
            import signal

            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.proc.wait(timeout=10)
        self._out.close()
        self._err.close()
        self._dir.cleanup()


# ---------------------------------------------------------------------------
# Sockets owned by a process tree (Linux /proc), for the egress row S01-SEC-58
# ---------------------------------------------------------------------------
def _children(pid: int) -> set[int]:
    tree, changed = {pid}, True
    stats = {}
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                stat = (p / "stat").read_text()
                stats[int(p.name)] = int(stat.rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
    while changed:
        changed = False
        for child, parent in stats.items():
            if parent in tree and child not in tree:
                tree.add(child)
                changed = True
    return tree


def _socket_inodes(pids: set[int]) -> set[str]:
    inodes = set()
    for pid in pids:
        fd_dir = Path(f"/proc/{pid}/fd")
        try:
            for fd in fd_dir.iterdir():
                try:
                    target = os.readlink(fd)
                except OSError:
                    continue
                if target.startswith("socket:["):
                    inodes.add(target[8:-1])
        except OSError:
            continue
    return inodes


def _decode_addr(hexaddr: str) -> tuple[str, int]:
    import ipaddress

    ip_hex, port_hex = hexaddr.split(":")
    raw = bytes.fromhex(ip_hex)
    if len(raw) == 4:
        ip = ipaddress.IPv4Address(raw[::-1])
    else:
        ip = ipaddress.IPv6Address(b"".join(raw[i : i + 4][::-1] for i in range(0, 16, 4)))
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
    return str(ip), int(port_hex, 16)


def process_sockets(pid: int) -> list[tuple[str, str, int, str, int]]:
    """[(proto, local_ip, local_port, remote_ip, remote_port)] for inet sockets of pid's tree."""
    pids = _children(pid)
    inodes = _socket_inodes(pids)
    out = []
    for proto in ("tcp", "tcp6", "udp", "udp6"):
        try:
            lines = Path(f"/proc/{pid}/net/{proto}").read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            cols = line.split()
            if len(cols) > 9 and cols[9] in inodes:
                lip, lport = _decode_addr(cols[1])
                rip, rport = _decode_addr(cols[2])
                out.append((proto, lip, lport, rip, rport))
    return out
