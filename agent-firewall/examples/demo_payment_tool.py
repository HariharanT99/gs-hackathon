"""
Demo: payment tool gated by Agent Firewall.

Prerequisites:
  1. Copy firewall.example.yaml -> firewall.yaml (or: agent-firewall init-policy)
  2. Start server: agent-firewall serve --policy ./firewall.yaml
  3. Run this script in another terminal.

Then open http://127.0.0.1:8000 , sign in (admin/admin123), and approve/reject.
"""

from __future__ import annotations

import os
import time

from agent_firewall import guarded_tool, set_current_user

# Ensure client points at local server
os.environ.setdefault("FIREWALL_URL", "http://127.0.0.1:8000")
os.environ.setdefault("FIREWALL_POLICY_PATH", os.path.abspath("firewall.yaml"))


@guarded_tool()
def send_payment(amount: float, to: str) -> str:
    print(f"[EXECUTED] Paid {amount} to {to}")
    return f"Paid {amount} to {to}"


def main() -> None:
    set_current_user("demo-agent-user")

    print("--- Low value (should auto-allow) ---")
    print(send_payment(amount=500, to="vendor_a"))

    print("\n--- High value (should require approval) ---")
    print(send_payment(amount=1500, to="vendor_b"))
    print(
        "\nOpen the dashboard, sign in, and Approve. "
        "This process keeps a background waiter alive for ~2 minutes."
    )
    # Keep process alive so the waiter can execute after approve.
    time.sleep(130)
    print("Done waiting.")


if __name__ == "__main__":
    main()
