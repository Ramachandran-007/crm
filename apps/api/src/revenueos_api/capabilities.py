"""S01 capability matrix (docs/security/CAPABILITY_POLICY.md §4.1). Server-derived only.

Capabilities are the union over the principal's KNOWN roles. Unknown role names grant nothing
(``["superadmin"]`` -> 403). Client-supplied capabilities are never read (the body rejects them
as unknown fields).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

__all__ = ["GOAL_CREATE", "GOAL_READ", "ROLE_CAPABILITIES", "has_capability"]

GOAL_CREATE: Final = "goal.create"
GOAL_READ: Final = "goal.read"

ROLE_CAPABILITIES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "business_owner": frozenset({GOAL_CREATE, GOAL_READ}),
        "enterprise_supervisor": frozenset({GOAL_CREATE, GOAL_READ}),
        "security_compliance": frozenset({GOAL_READ}),
        "platform_sre": frozenset(),  # admin plane only; never tenant data (§4.1)
        "agent": frozenset(),  # no agent runtime in S01
    }
)


def has_capability(roles: frozenset[str], capability: str) -> bool:
    return any(capability in ROLE_CAPABILITIES.get(role, frozenset()) for role in roles)
