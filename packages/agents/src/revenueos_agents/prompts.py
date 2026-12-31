"""The prompts: one pinned file per agent, at most 8 KiB.

The release file in ``packages/policy`` holds the SHA-256 of each one. The agent worker compares it with
``prompt_hashes`` at start and refuses to start if they differ (S04 design section 7.1). So a changed text needs a new
revision here and a new release. Nothing that a model or a customer wrote is ever put into a prompt.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.resources import files
from types import MappingProxyType
from typing import Final

from revenueos_contracts import DIRECTOR_AGENT, MAX_INSTRUCTIONS_BYTES, SpecialistAgent

__all__ = ["PROMPTS", "Prompt", "prompt_hashes"]

_VERSIONS: Final = {
    DIRECTOR_AGENT: "0.1.0",
    SpecialistAgent.RESEARCH.value: "0.1.0",
    SpecialistAgent.QUALIFICATION.value: "0.1.0",
}


@dataclass(frozen=True, slots=True)
class Prompt:
    agent: str
    revision: str
    sha256: str
    text: str = field(repr=False)


def _load(agent: str, version: str) -> Prompt:
    raw = (files(__package__) / "prompts" / f"{agent}.md").read_bytes()
    if not 0 < len(raw) <= MAX_INSTRUCTIONS_BYTES:
        raise ValueError(f"the prompt of {agent} is empty or too large")
    return Prompt(agent, f"{agent}-prompt@{version}", hashlib.sha256(raw).hexdigest(), raw.decode("utf-8"))


PROMPTS: Mapping[str, Prompt] = MappingProxyType({agent: _load(agent, v) for agent, v in _VERSIONS.items()})


def prompt_hashes() -> dict[str, str]:
    """Agent -> SHA-256 of the raw bytes of its file."""
    return {agent: prompt.sha256 for agent, prompt in PROMPTS.items()}
