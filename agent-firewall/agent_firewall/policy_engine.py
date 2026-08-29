from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

import yaml

from agent_firewall.models import PolicyAction, PolicyDecision


class PolicyEngine:
    """Load YAML policy rules and evaluate tool calls. First match wins."""

    def __init__(self, policy_path: str | Path | None = None, rules: list[dict] | None = None):
        self.policy_path = Path(policy_path) if policy_path else None
        self._rules: list[dict] = []
        self._users: list[dict] = []
        self._guards_config: dict[str, Any] = {}
        if rules is not None:
            self._rules = list(rules)
        elif self.policy_path is not None:
            self.reload()

    @property
    def rules(self) -> list[dict]:
        return list(self._rules)

    @property
    def users(self) -> list[dict]:
        return list(self._users)

    @property
    def guards_config(self) -> dict[str, Any]:
        """The ``guards:`` section from the policy YAML (injection, PII, etc.)."""
        return dict(self._guards_config)

    def reload(self) -> None:
        if self.policy_path is None:
            raise ValueError("No policy_path configured")
        if not self.policy_path.exists():
            raise FileNotFoundError(f"Policy file not found: {self.policy_path}")
        with self.policy_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        self._rules = list(data.get("rules") or [])
        self._users = list(data.get("users") or [])
        self._guards_config = dict(data.get("guards") or {})

    def evaluate(self, tool_name: str, payload: dict[str, Any] | None = None) -> PolicyDecision:
        payload = payload or {}
        for rule in self._rules:
            if self._matches(rule, tool_name, payload):
                action = PolicyAction(rule.get("action", "allow"))
                return PolicyDecision(
                    action=action,
                    risk_level=str(rule.get("risk_level", "medium")),
                    matched_rule=str(rule.get("name", "unnamed")),
                    timeout_seconds=int(rule.get("timeout_seconds", 120)),
                )
        return PolicyDecision(
            action=PolicyAction.ALLOW,
            risk_level="low",
            matched_rule="default-allow",
            timeout_seconds=0,
        )

    def _matches(self, rule: dict, tool_name: str, payload: dict[str, Any]) -> bool:
        match = rule.get("match") or {}
        pattern = match.get("tool_name")
        if pattern is not None and not self._tool_name_matches(str(pattern), tool_name):
            return False

        payload_rule = match.get("payload_contains")
        if payload_rule is not None:
            # Support a single dict OR a list of dicts (AND logic).
            conditions: list[dict]
            if isinstance(payload_rule, dict):
                conditions = [payload_rule]
            elif isinstance(payload_rule, list):
                conditions = payload_rule
            else:
                conditions = []

            for condition in conditions:
                if not self._payload_matches(condition, payload):
                    return False

        return True

    @staticmethod
    def _tool_name_matches(pattern: str, tool_name: str) -> bool:
        # Support glob and simple alternation via | inside a regex-ish pattern.
        # Prefer fnmatch for globs; if pattern contains | treat as regex.
        if "|" in pattern or pattern.startswith("^") or pattern.endswith("$"):
            return re.fullmatch(pattern, tool_name) is not None
        return fnmatch.fnmatchcase(tool_name, pattern)

    @staticmethod
    def _payload_matches(rule: dict, payload: dict[str, Any]) -> bool:
        field = rule.get("field")
        operator = rule.get("operator", "==")
        expected = rule.get("value")
        if field is None or field not in payload:
            return False
        actual = payload[field]
        try:
            if operator == ">":
                return actual > expected
            if operator == "<":
                return actual < expected
            if operator == ">=":
                return actual >= expected
            if operator == "<=":
                return actual <= expected
            if operator == "==":
                return actual == expected
            if operator == "contains":
                return str(expected) in str(actual)
        except TypeError:
            return False
        return False

