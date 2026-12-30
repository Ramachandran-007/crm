"""The check of the reviewed release at the start of the activity worker and the agent worker (S04 design section 7.1).

``revenueos_policy`` and ``revenueos_agents`` read their pinned files when they are imported. So nothing here and in the two
workers imports them before this check: a file that is changed, empty or missing has to end in one line, like every refusal.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .safety import SafetyError

if TYPE_CHECKING:
    from revenueos_policy import Release

log = logging.getLogger("revenueos_workers.startup")


def checked_release() -> Release:
    """The release, after a comparison with the prompts of this installation."""
    try:
        from revenueos_agents import prompt_hashes
        from revenueos_policy import load_release

        release = load_release()
        release.check_prompts(prompt_hashes())
    except Exception as exc:  # whatever it was: without the reviewed release there is no start
        log.error("the release cannot be used", extra={"event": "startup_check", "check": "release",
                                                       "exc_type": type(exc).__name__})  # fmt: skip
        raise SafetyError("release") from None
    return release
