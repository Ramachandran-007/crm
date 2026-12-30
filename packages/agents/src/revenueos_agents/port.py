"""The model port: the only thing an adapter has to do (S04 design section 4.1; repo ADR-007).

S04 has the mock adapter only (D-62). A later adapter follows the same rules:

* ``instructions`` is a pinned text of ours. ``data`` is one JSON document with text that other people wrote. An adapter
  keeps them in separate messages and never joins them, so nothing in the data can become an instruction.
* It does not block the event loop, and it ends when its task is cancelled. ``call_model`` does not rely on either.
* Its errors may say anything. ``call_model`` never shows, logs or keeps their text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

__all__ = ["ModelAgentAdapter", "ModelAnswer", "ModelRequest"]


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """One call: exactly what a provider would receive, and nothing that it does not need.

    So it holds no connection string, token, Temporal client, tenant ID or goal ID, and neither phase nor run number.
    """

    agent: str
    model_id: str
    prompt_revision: str
    instructions: str = field(repr=False)
    data: str = field(repr=False)
    max_output_tokens: int
    time_limit_s: float


@dataclass(frozen=True, slots=True)
class ModelAnswer:
    """What came back, not checked yet. A missing token count means that the full estimate is charged."""

    output: bytes = field(repr=False)
    tokens_in: int | None = None
    tokens_out: int | None = None


class ModelAgentAdapter(Protocol):
    @property
    def model_id(self) -> str:
        """The one model it calls. A run that was reserved for another one is not started: there is no fallback."""

    async def run(self, request: ModelRequest) -> ModelAnswer: ...
