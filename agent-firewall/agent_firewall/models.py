from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class PolicyAction(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


class PendingStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    EXECUTED = "executed"


class AuditDecision(str, Enum):
    AUTO_ALLOW = "auto_allow"
    AUTO_BLOCK = "auto_block"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    EXECUTED = "executed"


@dataclass(frozen=True)
class PolicyDecision:
    action: PolicyAction
    risk_level: str
    matched_rule: str
    timeout_seconds: int = 120

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "risk_level": self.risk_level,
            "matched_rule": self.matched_rule,
            "timeout_seconds": self.timeout_seconds,
        }
