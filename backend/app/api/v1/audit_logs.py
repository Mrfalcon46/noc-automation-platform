"""
Audit Logs REST API — Admin only, read-only (append-only table).

  GET /api/v1/audit-logs → List security audit trail entries
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_role
from app.models.audit import AuditLog
from app.models.user import User, UserRole

router = APIRouter()


class AuditLogResponse(BaseModel):
    id: int
    actor_id: int | None = None
    actor_email: str
    action: str
    target_type: str
    target_id: str | None = None
    outcome: str
    details: dict[str, Any] | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
    action: str | None = Query(None),
    target_type: str | None = Query(None),
    outcome: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    """List append-only security audit logs (Admin only)."""
    query = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if action:
        query = query.where(AuditLog.action == action)
    if target_type:
        query = query.where(AuditLog.target_type == target_type)
    if outcome:
        query = query.where(AuditLog.outcome == outcome)
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()
