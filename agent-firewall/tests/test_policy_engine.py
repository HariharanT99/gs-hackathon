"""Unit tests for the YAML policy engine."""

from agent_firewall.models import PolicyAction
from agent_firewall.policy_engine import PolicyEngine


RULES = [
    {
        "name": "high-value-payments",
        "match": {
            "tool_name": "send_payment",
            "payload_contains": {"field": "amount", "operator": ">", "value": 1000},
        },
        "action": "require_approval",
        "risk_level": "high",
        "timeout_seconds": 120,
    },
    {
        "name": "low-value-payments",
        "match": {
            "tool_name": "send_payment",
            "payload_contains": {"field": "amount", "operator": "<=", "value": 1000},
        },
        "action": "allow",
        "risk_level": "low",
    },
    {
        "name": "any-deletion",
        "match": {"tool_name": "delete_*"},
        "action": "require_approval",
        "risk_level": "high",
        "timeout_seconds": 90,
    },
    {
        "name": "block-transfer-all",
        "match": {"tool_name": "transfer_all_funds"},
        "action": "block",
        "risk_level": "high",
    },
]


def test_payment_over_1000_requires_approval():
    engine = PolicyEngine(rules=RULES)
    d = engine.evaluate("send_payment", {"amount": 1500, "to": "vendor"})
    assert d.action == PolicyAction.REQUIRE_APPROVAL
    assert d.matched_rule == "high-value-payments"


def test_payment_under_or_equal_1000_allows():
    engine = PolicyEngine(rules=RULES)
    d = engine.evaluate("send_payment", {"amount": 1000, "to": "vendor"})
    assert d.action == PolicyAction.ALLOW
    assert d.matched_rule == "low-value-payments"


def test_glob_delete_requires_approval():
    engine = PolicyEngine(rules=RULES)
    d = engine.evaluate("delete_user", {"id": 1})
    assert d.action == PolicyAction.REQUIRE_APPROVAL
    assert d.matched_rule == "any-deletion"


def test_block_rule():
    engine = PolicyEngine(rules=RULES)
    d = engine.evaluate("transfer_all_funds", {})
    assert d.action == PolicyAction.BLOCK


def test_no_match_default_allow():
    engine = PolicyEngine(rules=RULES)
    d = engine.evaluate("search_docs", {"q": "hello"})
    assert d.action == PolicyAction.ALLOW
    assert d.matched_rule == "default-allow"
