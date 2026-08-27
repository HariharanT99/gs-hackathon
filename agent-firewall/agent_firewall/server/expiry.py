from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from agent_firewall.db.models import AuditLog, PendingAction, utcnow
from agent_firewall.models import AuditDecision, PendingStatus

logger = logging.getLogger(__name__)


def expire_overdue(db: Session) -> int:
    now = utcnow()
    rows = (
        db.query(PendingAction)
        .filter(PendingAction.status == PendingStatus.PENDING.value)
        .all()
    )
    count = 0
    for row in rows:
        requested_at = row.requested_at
        if requested_at is None:
            continue
        # Normalize naive datetimes as UTC.
        if requested_at.tzinfo is None:
            from datetime import timezone

            requested_at = requested_at.replace(tzinfo=timezone.utc)
        deadline = requested_at + timedelta(seconds=row.timeout_seconds or 0)
        if now >= deadline:
            row.status = PendingStatus.EXPIRED.value
            row.decided_at = now
            db.add(
                AuditLog(
                    pending_action_id=row.id,
                    tool_name=row.tool_name,
                    payload_json=row.payload_json,
                    decision=AuditDecision.EXPIRED.value,
                    requested_by=row.requested_by,
                    decided_by=None,
                    matched_rule=row.matched_rule,
                    timestamp=now,
                )
            )
            count += 1
    if count:
        db.commit()
    return count


async def expiry_loop(session_factory, interval_seconds: float = 10.0) -> None:
    while True:
        try:
            db = session_factory()
            try:
                n = expire_overdue(db)
                if n:
                    logger.info("Expired %s pending action(s)", n)
            finally:
                db.close()
        except Exception:  # noqa: BLE001
            logger.exception("Expiry loop error")
        await asyncio.sleep(interval_seconds)
