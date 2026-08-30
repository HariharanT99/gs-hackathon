"""Composable guard pipeline.

A ``GuardPipeline`` chains multiple guard checks (injection, PII, policy)
into a single evaluation that runs before a tool executes.  Each check
produces a ``GuardResult`` and the pipeline returns the most restrictive
outcome.

Usage in the ``@guarded_tool`` decorator (automatic) or standalone::

    from agent_firewall.guards.pipeline import GuardPipeline

    pipeline = GuardPipeline(
        injection_enabled=True,
        injection_threshold=0.7,
        pii_enabled=True,
        pii_action="require_approval",
    )
    result = pipeline.evaluate("send_email", {"body": "call me at 555-1234"})
    print(result.action, result.guard_details)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from agent_firewall.guards.injection_detector import scan_payload_fields
from agent_firewall.guards.pii_masker import scan_payload_for_pii
from agent_firewall.models import PolicyAction

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GuardResult:
    """Outcome of running a guard pipeline on a tool call."""

    action: PolicyAction
    reason: str
    guard_details: dict[str, Any] = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return self.action == PolicyAction.BLOCK

    @property
    def needs_approval(self) -> bool:
        return self.action == PolicyAction.REQUIRE_APPROVAL

    @property
    def allowed(self) -> bool:
        return self.action == PolicyAction.ALLOW


# ---------------------------------------------------------------------------
# Action severity ordering (for combining multiple guard verdicts)
# ---------------------------------------------------------------------------

_ACTION_SEVERITY: dict[PolicyAction, int] = {
    PolicyAction.ALLOW: 0,
    PolicyAction.REQUIRE_APPROVAL: 1,
    PolicyAction.BLOCK: 2,
}


def _most_restrictive(a: PolicyAction, b: PolicyAction) -> PolicyAction:
    return a if _ACTION_SEVERITY.get(a, 0) >= _ACTION_SEVERITY.get(b, 0) else b


def _action_from_string(s: str) -> PolicyAction:
    """Flexible string → PolicyAction mapping."""
    s = s.lower().strip()
    if s in {"block", "auto_block"}:
        return PolicyAction.BLOCK
    if s in {"require_approval", "approval"}:
        return PolicyAction.REQUIRE_APPROVAL
    return PolicyAction.ALLOW


# ---------------------------------------------------------------------------
# GuardPipeline
# ---------------------------------------------------------------------------


class GuardPipeline:
    """Evaluate injection and PII guards before policy rules."""

    def __init__(
        self,
        *,
        injection_enabled: bool = False,
        injection_block_threshold: float = 0.8,
        injection_approval_threshold: float = 0.5,
        injection_scan_fields: list[str] | None = None,
        pii_enabled: bool = False,
        pii_action: str = "require_approval",
        pii_scan_fields: list[str] | None = None,
        pii_types_to_detect: list[str] | None = None,
    ) -> None:
        self.injection_enabled = injection_enabled
        self.injection_block_threshold = injection_block_threshold
        self.injection_approval_threshold = injection_approval_threshold
        self.injection_scan_fields = injection_scan_fields

        self.pii_enabled = pii_enabled
        self.pii_action = _action_from_string(pii_action)
        self.pii_scan_fields = pii_scan_fields
        self.pii_types_to_detect = pii_types_to_detect

    def evaluate(
        self,
        tool_name: str,
        payload: dict[str, Any],
    ) -> GuardResult:
        """Run all enabled guards and return the most restrictive outcome."""

        action = PolicyAction.ALLOW
        reasons: list[str] = []
        details: dict[str, Any] = {}

        # --- Injection guard ---
        if self.injection_enabled:
            inj_score, inj_matched = scan_payload_fields(
                payload, fields=self.injection_scan_fields
            )
            details["injection"] = {
                "score": round(inj_score, 3),
                "matched_patterns": inj_matched,
            }
            if inj_score >= self.injection_block_threshold:
                action = _most_restrictive(action, PolicyAction.BLOCK)
                reasons.append(
                    f"Injection score {inj_score:.2f} >= block threshold "
                    f"{self.injection_block_threshold}"
                )
            elif inj_score >= self.injection_approval_threshold:
                action = _most_restrictive(action, PolicyAction.REQUIRE_APPROVAL)
                reasons.append(
                    f"Injection score {inj_score:.2f} >= approval threshold "
                    f"{self.injection_approval_threshold}"
                )

        # --- PII guard ---
        if self.pii_enabled:
            pii_findings = scan_payload_for_pii(
                payload,
                fields=self.pii_scan_fields,
                types_to_detect=self.pii_types_to_detect,
            )
            details["pii"] = pii_findings
            if pii_findings:
                action = _most_restrictive(action, self.pii_action)
                flat_types = {
                    t for types in pii_findings.values() for t in types
                }
                reasons.append(
                    f"PII detected ({', '.join(sorted(flat_types))}) "
                    f"in field(s) {', '.join(sorted(pii_findings.keys()))}"
                )

        reason = "; ".join(reasons) if reasons else "guards_passed"
        return GuardResult(action=action, reason=reason, guard_details=details)

    @classmethod
    def from_policy_config(cls, config: dict[str, Any]) -> "GuardPipeline":
        """Build a pipeline from the ``guards`` section of a YAML policy file.

        Example YAML::

            guards:
              injection_detection:
                enabled: true
                block_threshold: 0.8
                approval_threshold: 0.5
                scan_fields: ["body", "query"]
              pii_policy:
                enabled: true
                action: require_approval
                scan_fields: ["body", "to"]
                types: [EMAIL, PHONE, CREDIT_CARD, SSN, IPV4]
        """

        injection_cfg = config.get("injection_detection") or {}
        pii_cfg = config.get("pii_policy") or {}

        return cls(
            injection_enabled=bool(injection_cfg.get("enabled", False)),
            injection_block_threshold=float(
                injection_cfg.get("block_threshold", 0.8)
            ),
            injection_approval_threshold=float(
                injection_cfg.get("approval_threshold", 0.5)
            ),
            injection_scan_fields=injection_cfg.get("scan_fields"),
            pii_enabled=bool(pii_cfg.get("enabled", False)),
            pii_action=str(pii_cfg.get("action", "require_approval")),
            pii_scan_fields=pii_cfg.get("scan_fields"),
            pii_types_to_detect=pii_cfg.get("types"),
        )
