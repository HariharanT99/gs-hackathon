from __future__ import annotations

from typing import Any

import requests

from agent_firewall.config import get_settings


class FirewallClientError(RuntimeError):
    pass


class FirewallClient:
    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        settings = get_settings(firewall_url=base_url)
        self.base_url = settings.firewall_url
        self.timeout = timeout

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _request(self, method: str, path: str, **kwargs) -> Any:
        try:
            resp = requests.request(method, self._url(path), timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise FirewallClientError(
                f"Agent Firewall backend unreachable at {self.base_url}: {exc}"
            ) from exc
        if resp.status_code >= 400:
            raise FirewallClientError(
                f"{method} {path} failed ({resp.status_code}): {resp.text}"
            )
        if resp.content:
            return resp.json()
        return None

    def create_pending(
        self,
        *,
        tool_name: str,
        payload: dict[str, Any],
        risk_level: str,
        matched_rule: str,
        requested_by: str,
        timeout_seconds: int,
    ) -> int:
        data = self._request(
            "POST",
            "/api/pending",
            json={
                "tool_name": tool_name,
                "payload": payload,
                "risk_level": risk_level,
                "matched_rule": matched_rule,
                "requested_by": requested_by,
                "timeout_seconds": timeout_seconds,
            },
        )
        return int(data["id"])

    def get_pending(self, pending_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/pending/{pending_id}")

    def mark_executed(self, pending_id: int, error_message: str | None = None) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/pending/{pending_id}/executed",
            json={"error_message": error_message},
        )

    def log_audit(
        self,
        *,
        tool_name: str,
        payload: dict[str, Any],
        decision: str,
        requested_by: str,
        matched_rule: str,
        pending_action_id: int | None = None,
        decided_by: str | None = None,
    ) -> None:
        self._request(
            "POST",
            "/api/audit",
            json={
                "tool_name": tool_name,
                "payload": payload,
                "decision": decision,
                "requested_by": requested_by,
                "matched_rule": matched_rule,
                "pending_action_id": pending_action_id,
                "decided_by": decided_by,
            },
        )
