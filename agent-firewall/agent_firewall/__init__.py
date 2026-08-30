"""Agent Firewall — human-in-the-loop tool call approval."""

from agent_firewall.context import set_current_user
from agent_firewall.decorator import guarded_tool
from agent_firewall.policy_engine import PolicyEngine
from agent_firewall.server.app import create_app

# Guard modules — injection detection, PII masking, groundedness checking.
from agent_firewall.guards.injection_detector import InjectionScore, score_chunk
from agent_firewall.guards.pii_masker import (
    PIIMasker,
    mask_pii,
    unmask_pii,
    reset_pii_masker,
    get_pii_mapping,
)
from agent_firewall.guards.groundedness_checker import (
    ClaimResult,
    GroundednessReport,
    check_groundedness,
    format_grounded_answer,
)
from agent_firewall.guards.pipeline import GuardPipeline, GuardResult

__all__ = [
    "guarded_tool",
    "set_current_user",
    "PolicyEngine",
    "create_app",
    # Guards
    "InjectionScore",
    "score_chunk",
    "PIIMasker",
    "mask_pii",
    "unmask_pii",
    "reset_pii_masker",
    "get_pii_mapping",
    "ClaimResult",
    "GroundednessReport",
    "check_groundedness",
    "format_grounded_answer",
    "GuardPipeline",
    "GuardResult",
]

__version__ = "0.2.0"

