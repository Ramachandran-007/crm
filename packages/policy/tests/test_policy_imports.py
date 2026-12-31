"""``revenueos_policy`` with all its modules loads nothing that it must stay apart from, also not through another package."""

from __future__ import annotations

import subprocess
import sys

NOT_LOADED = ("temporalio", "revenueos_usage", "revenueos_agents", "revenueos_orchestrator")
LOAD = """
import importlib, pkgutil, sys
import revenueos_policy as package
for module in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
    importlib.import_module(module.name)
print(sorted(name for name in sys.argv[1:] if name in sys.modules))
"""


def test_the_package_loads_nothing_it_must_stay_apart_from() -> None:
    r = subprocess.run([sys.executable, "-c", LOAD, *NOT_LOADED], capture_output=True, text=True, timeout=60)
    assert (r.returncode, r.stdout.strip()) == (0, "[]"), r.stdout + r.stderr
