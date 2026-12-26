"""A loopback endpoint that answers Temporal calls as the test wants (QA-owned; S03-SEC-33, -34, -65).

It speaks just enough HTTP/2 for the SDK: it answers every call that names no goal (GetSystemInfo) with an
empty message, and each call that names a goal with the behaviour set for this goal. A call is recognised by the goal's
workflow ID in its message, so no header has to be decoded. Nothing here is taken from the product or its tests.
"""

from __future__ import annotations

import base64
import gzip
import re
import socket
import struct
import threading
import time
from collections import defaultdict
from contextlib import suppress

from google.protobuf.any_pb2 import Any as AnyMessage
from temporalio.api.errordetails.v1 import WorkflowExecutionAlreadyStartedFailure
from temporalio.api.workflowservice.v1 import SignalWithStartWorkflowExecutionResponse

DATA, HEADERS, SETTINGS, PING = 0, 1, 4, 6
END_STREAM, END_HEADERS, ACK = 0x1, 0x4, 0x1
OK, CANCELLED, UNKNOWN, INVALID_ARGUMENT, DEADLINE_EXCEEDED, NOT_FOUND, ALREADY_EXISTS, PERMISSION_DENIED = range(8)
RESOURCE_EXHAUSTED, FAILED_PRECONDITION, UNAVAILABLE = 8, 9, 14
HANG, CUT = "hang", "cut"  # no answer at all; the connection is closed
STARTED = SignalWithStartWorkflowExecutionResponse(run_id="qa-run", started=True).SerializeToString()
_GOAL = re.compile(rb"goal/[0-9a-f-]{36}/([0-9a-f-]{36})")
_TEXT = "qa-fake-status-text"  # must never appear in a log: only fixed codes may (design section 2.4)


def _literal(name: str, value: str) -> bytes:
    """One header, not compressed and not indexed (RFC 7541, 6.2.2). Both parts are shorter than 127 bytes unless noted."""
    out = b"\x00"
    for part in (name.encode(), value.encode()):
        size = len(part)
        if size < 127:
            out += bytes([size])
        else:
            out += b"\x7f"
            size -= 127
            while size >= 128:
                out += bytes([size % 128 + 128])
                size //= 128
            out += bytes([size])
        out += part
    return out


def _status(code: int) -> bytes:
    out = _literal("grpc-status", str(code)) + _literal("grpc-message", _TEXT)
    if code == ALREADY_EXISTS:  # the SDK tells "already started" from other conflicts by this detail
        detail = AnyMessage()
        detail.Pack(WorkflowExecutionAlreadyStartedFailure(run_id="qa-run"))
        inner = detail.SerializeToString()
        status = b"\x08" + bytes([code]) + b"\x1a" + bytes([len(inner)]) + inner  # google.rpc.Status: code, details
        out += _literal("grpc-status-details-bin", base64.b64encode(status).decode().rstrip("="))
    return out


class FakeTemporal:
    def __init__(self) -> None:
        self.answers: dict[str, int | str | float] = defaultdict(lambda: OK)  # goal ID -> status, HANG, CUT, or seconds before OK
        self.calls: list[tuple[float, str]] = []  # (time.time(), goal ID)
        self._server = socket.create_server(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{self._server.getsockname()[1]}"
        self._open: list[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def count(self, goal: str) -> int:
        return sum(g == goal for _, g in self.calls)

    def close(self) -> None:
        with suppress(OSError):
            self._server.shutdown(socket.SHUT_RDWR)  # otherwise the waiting ``accept`` would still take one connection
        self._server.close()
        for conn in self._open:
            conn.close()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            self._open.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        lock, bodies = threading.Lock(), defaultdict(bytes)

        def send(kind: int, flags: int, stream: int, data: bytes) -> None:
            with lock:
                conn.sendall(struct.pack(">I", len(data))[1:] + bytes([kind, flags]) + struct.pack(">I", stream) + data)

        def answer(stream: int, code: int, message: bytes = STARTED) -> None:
            head = b"\x88" + _literal("content-type", "application/grpc")  # 0x88: ":status: 200" of the static table
            if code != OK:
                send(HEADERS, END_HEADERS | END_STREAM, stream, head + _status(code))
                return
            send(HEADERS, END_HEADERS, stream, head)
            send(DATA, 0, stream, b"\x00" + struct.pack(">I", len(message)) + message)
            send(HEADERS, END_HEADERS | END_STREAM, stream, _literal("grpc-status", "0"))

        def late(stream: int, seconds: float) -> None:
            time.sleep(seconds)
            try:
                answer(stream, OK)
            except OSError:
                pass  # the caller has gone: that is what its hard limit does

        try:
            with conn, conn.makefile("rb") as stream_in:
                stream_in.read(24)  # the client's preface
                send(SETTINGS, 0, 0, b"")
                while len(head := stream_in.read(9)) == 9:
                    size, kind, flags = int.from_bytes(head[:3]), head[3], head[4]
                    stream, data = int.from_bytes(head[5:]) & 0x7FFFFFFF, stream_in.read(size)
                    if kind == SETTINGS and not flags & ACK:
                        send(SETTINGS, ACK, 0, b"")
                    elif kind == PING and not flags & ACK:
                        send(PING, ACK, 0, data)
                    if kind == DATA:
                        bodies[stream] += data
                    if kind not in (DATA, HEADERS) or not flags & END_STREAM:
                        continue
                    body = bodies.pop(stream, b"")  # one byte "compressed", four bytes length, message
                    found = _GOAL.search(gzip.decompress(body[5:]) if body[:1] == b"\x01" else body)
                    if found is None:
                        answer(stream, OK, b"")
                        continue
                    goal = found[1].decode()
                    self.calls.append((time.time(), goal))
                    what = self.answers[goal]
                    if what == CUT:
                        return
                    if isinstance(what, float):
                        threading.Thread(target=late, args=(stream, what), daemon=True).start()
                    elif what != HANG:
                        answer(stream, int(what))
        except OSError:
            return
