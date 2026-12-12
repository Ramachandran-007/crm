"""Industry pack manifest (``pack.yaml``) schema (blueprint §2.2).

This module validates the parsed manifest mapping; YAML parsing (safe loader
only) is the caller's responsibility so the contracts stay dependency-free.
A pack is signed/versioned configuration, never agent-generated code.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from ._base import ContractModel, SemVer, Slug
from .goals import GoalType

__all__ = ["IndustryPackManifestV1", "PackEntity", "PackReleaseStatus"]


class PackReleaseStatus(StrEnum):
    EXPERIMENTAL = "experimental"
    PILOT = "pilot"
    GENERAL = "general"
    DEPRECATED = "deprecated"


class PackEntity(StrEnum):
    ORGANIZATION = "organization"
    PERSON = "person"
    OPPORTUNITY = "opportunity"
    MEETING = "meeting"
    PROPOSAL = "proposal"


def _safe_relpath(value: str) -> str:
    parts = value.split("/")
    if value.startswith("/") or "\\" in value or any(p in ("", ".", "..") for p in parts):
        raise ValueError("must be a normalized relative path inside the pack")
    return value


RelPath = Annotated[
    str,
    Field(pattern=r"^[a-z0-9_][a-z0-9_./-]{0,127}$"),
    AfterValidator(_safe_relpath),
]
Jurisdiction = Annotated[str, Field(pattern=r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")]
Capability = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$")]

_LIST = {"min_length": 1, "max_length": 64}


class IndustryPackManifestV1(ContractModel):
    api_version: Literal["revenueos/v1"]
    pack_id: Slug
    version: SemVer
    jurisdictions: Annotated[list[Jurisdiction], Field(**_LIST)]
    entities: Annotated[list[PackEntity], Field(**_LIST)]
    goal_types: Annotated[list[GoalType], Field(**_LIST)]
    qualification_schema: RelPath
    policy_bundle: RelPath
    allowed_tools: Annotated[list[Capability], Field(**_LIST)]
    prohibited_actions: Annotated[list[Slug], Field(**_LIST)]
    connectors: Annotated[list[Slug], Field(min_length=0, max_length=64)]
    evaluation_suite: RelPath
    release_status: PackReleaseStatus

    @model_validator(mode="after")
    def _consistency(self) -> IndustryPackManifestV1:
        for name in (
            "jurisdictions",
            "entities",
            "goal_types",
            "allowed_tools",
            "prohibited_actions",
            "connectors",
        ):
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must not contain duplicates")
        allowed_verbs = {t.replace(".", "_") for t in self.allowed_tools} | set(self.allowed_tools)
        clash = allowed_verbs & set(self.prohibited_actions)
        if clash:
            raise ValueError("an action cannot be both allowed and prohibited")
        return self

    @property
    def ref(self) -> str:
        """``pack_id@version`` as used in ``GoalCreateV1.industry_pack``."""
        return f"{self.pack_id}@{self.version}"
