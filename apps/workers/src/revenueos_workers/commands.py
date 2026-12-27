"""Entry points of the S03 and S04 processes. Each one runs ``main() -> int`` of its own module (design section 9).

A module that does not exist yet gives one line and exit 2, like every other refusal (``cli.py``), not a stack trace.
The imports are plain statements, so that the import checks see them.
"""

from __future__ import annotations

import sys


def _not_built(exc: ModuleNotFoundError, command: str, module: str) -> int:
    if exc.name != f"{__package__}.{module}":
        raise exc  # the module is there; something that it imports is missing
    print(f"startup_refused:not_built:{command} (this command does not exist yet)", file=sys.stderr, flush=True)
    return 2


def workflow_worker() -> int:
    try:
        from .workflow_worker import main  # type: ignore[import-not-found, import-untyped, unused-ignore]
    except ModuleNotFoundError as exc:
        return _not_built(exc, "revenueos-workflow-worker", "workflow_worker")
    return int(main())


def activity_worker() -> int:
    try:
        from .activity_worker import main  # type: ignore[import-not-found, import-untyped, unused-ignore]
    except ModuleNotFoundError as exc:
        return _not_built(exc, "revenueos-activity-worker", "activity_worker")
    return int(main())


def agent_worker() -> int:
    try:
        from .agent_worker import main  # type: ignore[import-not-found, import-untyped, unused-ignore]
    except ModuleNotFoundError as exc:
        return _not_built(exc, "revenueos-agent-worker", "agent_worker")
    return int(main())


def monitor() -> int:
    try:
        from .monitor import main  # type: ignore[import-not-found, import-untyped, unused-ignore]
    except ModuleNotFoundError as exc:
        return _not_built(exc, "revenueos-monitor", "monitor")
    return int(main())
