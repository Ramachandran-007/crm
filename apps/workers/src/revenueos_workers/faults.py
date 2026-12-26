"""The hook that production code calls. The real faults live in ``fault_inject`` (test only)."""

from __future__ import annotations

from uuid import UUID


class Faults:
    """Does nothing. This is what every process outside a fault test uses."""

    point: str | None = None

    def at(self, point: str, subject: UUID | None = None) -> None:
        """Called at each named point; ``subject`` is the event (relay) or the goal (activity, monitor), once known."""

    def loses_commit(self, event_id: UUID) -> bool:
        """True: the consumer reports success although its transaction is rolled back."""
        return False
