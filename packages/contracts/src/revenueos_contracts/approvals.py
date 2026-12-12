"""Approval request / decision contracts (blueprint §10.3, §11.3).

An approval binds to an exact scope. Any change of recipients, message
hashes, channel, policy, risk or expiry produces a different ``scope_hash`` and
therefore invalidates the prior approval. A decision is never a free-text
"yes": it must name the ``approval_id`` AND echo the ``scope_hash`` it saw.

Not used before outbound is enabled (S00/S01: contracts only).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, StrictBool, model_validator

from ._base import (
    ContractModel,
    OpaqueId,
    Rfc3339Datetime,
    SafeText,
    Sha256Ref,
    VersionedRef,
)
from .hashing import canonical_request_hash

__all__ = [
    "ApprovalChannel",
    "ApprovalDecisionKind",
    "ApprovalDecisionV1",
    "ApprovalKind",
    "ApprovalRequestV1",
    "ApprovalScopeV1",
    "RiskTier",
    "approval_scope_hash",
]


class RiskTier(StrEnum):
    R0 = "R0"  # informational
    R1 = "R1"  # internal reversible
    R2 = "R2"  # external bounded
    R3 = "R3"  # contractual or sensitive
    R4 = "R4"  # prohibited - always deny, no approval route


class ApprovalKind(StrEnum):
    ONE_TIME_OUTREACH_BATCH = "one_time_outreach_batch"
    CAMPAIGN = "campaign"


class ApprovalChannel(StrEnum):
    EMAIL = "email"
    CALENDAR = "calendar"


class ApprovalDecisionKind(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class ApprovalScopeV1(ContractModel):
    recipient_ids: Annotated[list[OpaqueId], Field(min_length=1, max_length=500)]
    channel: ApprovalChannel
    message_hashes: Annotated[list[Sha256Ref], Field(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def _unique(self) -> ApprovalScopeV1:
        if len(set(self.recipient_ids)) != len(self.recipient_ids):
            raise ValueError("recipient_ids must be unique")
        if len(set(self.message_hashes)) != len(self.message_hashes):
            raise ValueError("message_hashes must be unique")
        return self


def approval_scope_hash(scope: ApprovalScopeV1) -> str:
    """``sha256:<hex>`` over the canonical JSON of the scope."""
    return "sha256:" + canonical_request_hash(scope.model_dump(mode="json"))


class ApprovalRequestV1(ContractModel):
    """Server-authored approval card. ``tenant_id`` is server-derived and is
    never accepted from a client or a model."""

    approval_id: UUID
    tenant_id: UUID
    action_id: UUID
    approval_kind: ApprovalKind
    scope: ApprovalScopeV1
    scope_hash: Sha256Ref
    requested_policy_version: VersionedRef
    risk_tier: RiskTier
    created_at: Rfc3339Datetime
    expires_at: Rfc3339Datetime
    requires_step_up: StrictBool
    approval_text: Annotated[SafeText, Field(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def _rules(self) -> ApprovalRequestV1:
        if self.risk_tier is RiskTier.R4:
            raise ValueError("R4 actions are always denied; no approval request may exist")
        if self.risk_tier in (RiskTier.R0, RiskTier.R1):
            raise ValueError("R0/R1 actions do not use per-action approval requests")
        if self.risk_tier is RiskTier.R3 and not self.requires_step_up:
            raise ValueError("R3 approvals require step-up authentication")
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be after created_at")
        if self.scope_hash != approval_scope_hash(self.scope):
            raise ValueError("scope_hash does not match scope")
        return self


class ApprovalDecisionV1(ContractModel):
    """Body of ``POST /v1/approvals/{id}/decision``. The approver identity and
    tenant come from the authenticated (step-up) session, never the body."""

    approval_id: UUID
    decision: ApprovalDecisionKind
    scope_hash: Sha256Ref
    requested_policy_version: VersionedRef
    reason: Annotated[SafeText, Field(min_length=1, max_length=500)] | None = None
