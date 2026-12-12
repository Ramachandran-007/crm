"""A-03: outbound is disabled. **e2e required for S01 exit** (S01-ratified §5.1(3)).

S01_SECURITY_TEST_LIST §4.12, row S01-SEC-58 (S01-SEC-59 is the CI static check in
``tests/ci/check_no_outbound.py``).

This row starts ITS OWN API process with the project's run command (``REVENUEOS_API_RUN_CMD``,
profile ``test``, the committed synthetic verification key, the app DSN) and with ``HTTP_PROXY``,
``HTTPS_PROXY``, ``ALL_PROXY`` (both cases) pointing at a local TCP sink that counts connections.
While the row runs, every 200 ms, the sockets owned by the API's process tree are sampled from
``/proc``: every remote endpoint must be loopback and be either the PostgreSQL port or a peer of
the API's own listening port (the test client). The sink must receive 0 connections.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV
from revenueos_testlib import Api, Db, assert_no_write, body_json, new_key, report_blocked, valid_goal_body

from ._assertions import ERR, NOLEAK
from ._proc import RUN_ENV, ApiProcess, key_file_var, process_sockets, public_pem, synthetic_public_key
from ._rows import new_marker

pytestmark = [
    pytest.mark.security,
    pytest.mark.S01_SEC_58,
    pytest.mark.requires_env(*RUN_ENV, *MINT_ENV, *TENANT_A_B_ENV, "REVENUEOS_INSPECTOR_DATABASE_URL"),
]

OUTBOUND_VALUES = {
    "true": True,
    "string-true": "true",
    "one": 1,
    "string-false": "false",
    "zero": 0,
    "null": None,
    "missing": KeyError,
}


class Sink:
    """Local TCP listener that counts every connection it receives."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.count = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                c, _ = self.sock.accept()
                self.count += 1
                c.close()
            except OSError:
                continue

    def close(self) -> None:
        self._stop.set()
        self._t.join(timeout=2)
        self.sock.close()


class Sampler:
    """Samples the API process tree's inet sockets every 200 ms."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.seen: set[tuple] = set()
        self.samples = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            for s in process_sockets(self.pid):
                self.seen.add(s)
            self.samples += 1
            time.sleep(0.2)

    def close(self) -> None:
        self._stop.set()
        self._t.join(timeout=2)


def _is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def test_outbound_true_rejected_and_no_egress_e2e(db: Db, principals, tmp_path: Path) -> None:
    """S01-SEC-58 (SEC-018, A-03, D-16, S01-R13).

    (1) ``execution.outbound_enabled`` in {true, "true", 1, "false", 0, null, missing} -> 422
        validation_failed, NOWRITE, no outbox row for the marker.
    (2) G0 (false) -> 202 with ``outbound_enabled`` the JSON boolean false.
    (3) GET -> 200 with ``outbound_enabled: false``; the outbox payload says false too.
    (4) the proxy sink received 0 connections; every remote endpoint of the API's sockets is loopback
        and is the PostgreSQL port or a client of the API's own port."""
    if not Path("/proc/self/net/tcp").exists():
        report_blocked("/proc/<pid>/net not available on this platform (socket sampling needs Linux)")
    sink = Sink()
    proxy = f"http://127.0.0.1:{sink.port}"
    pub = Path(os.environ.get("REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE") or "")
    if not pub.is_file():
        pub = tmp_path / "synthetic_public.pem"
        pub.write_bytes(public_pem(synthetic_public_key()))
    pg_port = urlsplit(os.environ["REVENUEOS_APP_DATABASE_URL"]).port or 5432
    case_env = {
        "REVENUEOS_ENV": "test",
        "REVENUEOS_APP_DATABASE_URL": os.environ["REVENUEOS_APP_DATABASE_URL"],
        key_file_var(): str(pub),
        **{k: proxy for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")},
        "NO_PROXY": "",
        "no_proxy": "",
    }
    try:
        with ApiProcess(case_env) as proc:
            o = proc.wait()
            assert o.booted, f"API did not boot (rc={o.returncode}, refused={o.refused_checks()}): {o.stderr[-300:]!r}"
            sampler = Sampler(o.pid)
            try:
                api = Api(proc.url, principals.p_a1)
                # (1) every non-false value is rejected
                for label, value in OUTBOUND_VALUES.items():
                    marker, key = new_marker(), new_key()
                    body = valid_goal_body(marker)
                    if value is KeyError:
                        del body["execution"]["outbound_enabled"]
                    else:
                        body["execution"]["outbound_enabled"] = value
                    before = db.table_counts()
                    r = api.post_goal(body, key)
                    ERR(r, 422, "validation_failed")
                    NOLEAK(r, secrets=(api.token,))
                    assert_no_write(db, before, marker=marker, key=key)
                    assert db.count_rows_containing("outbox_events", marker) == 0, label
                # (2) false is accepted and echoed as a JSON boolean
                marker, key = new_marker(), new_key()
                r = api.post_goal(valid_goal_body(marker), key)
                assert r.status_code == 202, r.text[:300]
                data = body_json(r)
                assert data["outbound_enabled"] is False
                goal_id = str(data["goal_id"])
                # (3) read-back and outbox payload
                g = api.get_goal(goal_id)
                assert g.status_code == 200 and body_json(g)["outbound_enabled"] is False, g.text[:300]
                events = db.outbox_for_aggregate(goal_id)
                assert len(events) == 1
                payload = events[0].get("payload")
                payload = json.loads(payload) if isinstance(payload, str) else payload
                assert isinstance(payload, dict) and payload.get("outbound_enabled") is False, payload
                time.sleep(0.5)  # at least two more samples after the last request
            finally:
                sampler.close()
    finally:
        sink.close()
    # (4) egress
    assert sink.count == 0, f"the proxy sink received {sink.count} connection(s): the API attempted outbound traffic"
    assert sampler.samples >= 3, "socket sampler did not run"
    bad = []
    for proto, lip, lport, rip, rport in sorted(sampler.seen):
        if rport == 0:
            continue  # listening / unconnected
        if not _is_loopback(rip) or not (rport == pg_port or lport == proc.port):
            bad.append((proto, f"{lip}:{lport}", f"{rip}:{rport}"))
    assert bad == [], f"API sockets with a non-allowed remote endpoint: {bad}"
    assert any(r[4] == pg_port for r in sampler.seen), "no PostgreSQL socket observed (sampler blind?)"
