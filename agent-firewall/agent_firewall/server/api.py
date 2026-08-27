from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agent_firewall.db.models import AuditLog, PendingAction, utcnow
from agent_firewall.models import AuditDecision, PendingStatus
from agent_firewall.server.auth import CurrentUser, DbSession

api_router = APIRouter(prefix="/api", tags=["api"])


class PendingCreate(BaseModel):
    tool_name: str
    payload: dict[str, Any] = Field(default_factory=dict)
    risk_level: str = "medium"
    matched_rule: str = ""
    requested_by: str = "unknown"
    timeout_seconds: int = 120


class DecideBody(BaseModel):
    status: str  # approved | rejected
    reason: str | None = None


class ExecutedBody(BaseModel):
    error_message: str | None = None


class AuditCreate(BaseModel):
    tool_name: str
    payload: dict[str, Any] = Field(default_factory=dict)
    decision: str
    requested_by: str = "unknown"
    matched_rule: str = ""
    pending_action_id: int | None = None
    decided_by: str | None = None


def _serialize_pending(row: PendingAction) -> dict[str, Any]:
    return {
        "id": row.id,
        "tool_name": row.tool_name,
        "payload": json.loads(row.payload_json or "{}"),
        "payload_json": row.payload_json,
        "risk_level": row.risk_level,
        "matched_rule": row.matched_rule,
        "status": row.status,
        "requested_by": row.requested_by,
        "requested_at": row.requested_at.isoformat() if row.requested_at else None,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "reason": row.reason,
        "timeout_seconds": row.timeout_seconds,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
        "error_message": row.error_message,
    }


def _serialize_audit(row: AuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "pending_action_id": row.pending_action_id,
        "tool_name": row.tool_name,
        "payload": json.loads(row.payload_json or "{}"),
        "decision": row.decision,
        "requested_by": row.requested_by,
        "decided_by": row.decided_by,
        "timestamp": row.timestamp.isoformat() if row.timestamp else None,
        "matched_rule": row.matched_rule,
    }


def _add_audit(
    db: Session,
    *,
    tool_name: str,
    payload_json: str,
    decision: str,
    requested_by: str,
    matched_rule: str,
    pending_action_id: int | None = None,
    decided_by: str | None = None,
) -> AuditLog:
    row = AuditLog(
        pending_action_id=pending_action_id,
        tool_name=tool_name,
        payload_json=payload_json,
        decision=decision,
        requested_by=requested_by,
        decided_by=decided_by,
        matched_rule=matched_rule,
        timestamp=utcnow(),
    )
    db.add(row)
    return row


@api_router.post("/pending")
def create_pending(body: PendingCreate, db: DbSession) -> dict[str, Any]:
    row = PendingAction(
        tool_name=body.tool_name,
        payload_json=json.dumps(body.payload, default=str),
        risk_level=body.risk_level,
        matched_rule=body.matched_rule,
        status=PendingStatus.PENDING.value,
        requested_by=body.requested_by,
        requested_at=utcnow(),
        timeout_seconds=body.timeout_seconds,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, **_serialize_pending(row)}


@api_router.get("/pending")
def list_pending(
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[dict[str, Any]]:
    q = db.query(PendingAction).order_by(PendingAction.requested_at.desc())
    if status_filter:
        q = q.filter(PendingAction.status == status_filter)
    return [_serialize_pending(r) for r in q.all()]


@api_router.get("/pending/{pending_id}")
def get_pending(pending_id: int, db: DbSession) -> dict[str, Any]:
    row = db.get(PendingAction, pending_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Pending action not found")
    return _serialize_pending(row)


@api_router.post("/decide/{pending_id}")
def decide(pending_id: int, body: DecideBody, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    if body.status not in {PendingStatus.APPROVED.value, PendingStatus.REJECTED.value}:
        raise HTTPException(status_code=400, detail="status must be approved or rejected")
    row = db.get(PendingAction, pending_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Pending action not found")
    if row.status != PendingStatus.PENDING.value:
        raise HTTPException(status_code=409, detail=f"Already decided: {row.status}")

    row.status = body.status
    row.decided_by = user.display_name or user.username
    row.decided_at = utcnow()
    row.reason = body.reason
    _add_audit(
        db,
        tool_name=row.tool_name,
        payload_json=row.payload_json,
        decision=body.status,
        requested_by=row.requested_by,
        matched_rule=row.matched_rule,
        pending_action_id=row.id,
        decided_by=row.decided_by,
    )
    db.commit()
    db.refresh(row)
    return _serialize_pending(row)


@api_router.post("/pending/{pending_id}/executed")
def mark_executed(pending_id: int, body: ExecutedBody, db: DbSession) -> dict[str, Any]:
    row = db.get(PendingAction, pending_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Pending action not found")
    if row.status not in {PendingStatus.APPROVED.value, PendingStatus.EXECUTED.value}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot mark executed from status={row.status}",
        )
    row.status = PendingStatus.EXECUTED.value
    row.executed_at = utcnow()
    row.error_message = body.error_message
    _add_audit(
        db,
        tool_name=row.tool_name,
        payload_json=row.payload_json,
        decision=AuditDecision.EXECUTED.value,
        requested_by=row.requested_by,
        matched_rule=row.matched_rule,
        pending_action_id=row.id,
        decided_by=row.decided_by,
    )
    db.commit()
    db.refresh(row)
    return _serialize_pending(row)


@api_router.get("/audit")
def list_audit(
    db: DbSession,
    tool_name: str | None = None,
    decision: str | None = None,
) -> list[dict[str, Any]]:
    q = db.query(AuditLog).order_by(AuditLog.timestamp.desc())
    if tool_name:
        q = q.filter(AuditLog.tool_name == tool_name)
    if decision:
        q = q.filter(AuditLog.decision == decision)
    return [_serialize_audit(r) for r in q.limit(500).all()]


@api_router.post("/audit")
def create_audit(body: AuditCreate, db: DbSession) -> dict[str, Any]:
    row = _add_audit(
        db,
        tool_name=body.tool_name,
        payload_json=json.dumps(body.payload, default=str),
        decision=body.decision,
        requested_by=body.requested_by,
        matched_rule=body.matched_rule,
        pending_action_id=body.pending_action_id,
        decided_by=body.decided_by,
    )
    db.commit()
    db.refresh(row)
    return _serialize_audit(row)
