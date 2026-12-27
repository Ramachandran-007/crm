#!/usr/bin/env python3
"""A free loopback port for a throwaway stack or process of the tests (SR-131).

Asking the system for one (``bind`` to port 0) and closing the socket again gives a port of the range for outgoing
connections: until the other process uses it, and whenever that process restarts, a connection may take it. So the port
is drawn from ``RANDOM_PORTS`` in ``test-ports.sh``, below that range. It is tested with ``bind``, because a connect does
not see a port that an outgoing connection holds; one that is not free is replaced by another.

    from free_test_port import free_test_ports        # Python
    free_test_port.py [PORT ...]                      # prints one; not one of the ports given (test-ports.sh calls this)
"""

from __future__ import annotations

import random
import re
import socket
import sys
from collections.abc import Collection
from pathlib import Path

PORTS_FILE = Path(__file__).resolve().parent / "test-ports.sh"


def random_ports(text: str | None = None) -> range:
    m = re.search(r"(?m)^RANDOM_PORTS=\((\d+) (\d+)\)", PORTS_FILE.read_text(encoding="utf-8") if text is None else text)
    if not m:
        raise RuntimeError(f"no RANDOM_PORTS in {PORTS_FILE.name}")
    return range(int(m[1]), int(m[2]) + 1)


def free_test_ports(count: int, taken: Collection[int] = (), among: range | None = None) -> list[int]:
    """``count`` different ports, all free at the same moment."""
    among = random_ports() if among is None else among
    held: list[socket.socket] = []
    try:
        for port in random.sample(among, len(among)):
            if len(held) == count:
                break
            if port in taken:
                continue
            s = socket.socket()
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                s.close()
            else:
                held.append(s)
        if len(held) < count:
            raise RuntimeError(f"fewer than {count} free ports on 127.0.0.1 from {among[0]} to {among[-1]}")
        return [int(s.getsockname()[1]) for s in held]
    finally:
        for s in held:
            s.close()


if __name__ == "__main__":
    print(free_test_ports(1, {int(p) for p in sys.argv[1:]})[0])
