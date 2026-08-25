"""
Alerts REST API Endpoints.

  GET  /api/v1/alerts                → List alerts with filtering and pagination
  GET  /api/v1/alerts/stats/summary  → Summary metrics (counts by severity/status)
  GET  /api/v1/alerts/{alert_id}     → Get single alert with state history
  POST /api/v1/alerts/{alert_id}/ack → Acknowledge an active alert
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.models.alert import Alert, AlertHistory
from app.models.user import User, UserRole
from app.schemas.alert import (
    AlertAcknowledgeRequest,
    AlertResponse,
)
from app.services.librenms import LibreNMSClient

router = APIRouter()


@router.get("/stats/summary")
async def get_alert_summary(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Aggregate alert counts by severity and status for the dashboard."""
    active_count = await db.scalar(
        select(func.count(Alert.id)).where(Alert.status == "active")
    )
    critical_count = await db.scalar(
        select(func.count(Alert.id)).where(Alert.status == "active", Alert.severity == "critical")
    )
    warning_count = await db.scalar(
        select(func.count(Alert.id)).where(Alert.status == "active", Alert.severity == "warning")
    )
    ack_count = await db.scalar(
        select(func.count(Alert.id)).where(Alert.status == "acknowledged")
    )
    cleared_count = await db.scalar(
        select(func.count(Alert.id)).where(Alert.status == "cleared")
    )

    return {
        "active_total": active_count or 0,
        "critical_active": critical_count or 0,
        "warning_active": warning_count or 0,
        "acknowledged": ack_count or 0,
        "cleared": cleared_count or 0,
    }


@router.get("", response_model=list[AlertResponse])
async def list_alerts(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status: str | None = Query(None, description="Filter by status (active, acknowledged, cleared)"),
    severity: str | None = Query(None, description="Filter by severity (critical, warning, ok)"),
    device_id: int | None = Query(None, description="Filter by device ID"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """List alerts with optional filtering and pagination."""
    query = select(Alert).options(selectinload(Alert.history)).order_by(Alert.last_triggered_at.desc())

    if status:
        query = query.where(Alert.status == status)
    if severity:
        query = query.where(Alert.severity == severity)
    if device_id:
        query = query.where(Alert.device_id == device_id)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    alerts = result.scalars().all()
    return alerts


@router.get("/{alert_id}", response_model=AlertResponse)
async def get_alert(
    alert_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Retrieve an individual alert along with its event transition history."""
    query = select(Alert).options(selectinload(Alert.history)).where(Alert.id == alert_id)
    result = await db.execute(query)
    alert = result.scalar_one_or_none()

    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert with ID {alert_id} not found",
        )
    return alert


@router.post("/{alert_id}/ack", response_model=AlertResponse)
async def acknowledge_alert(
    alert_id: int,
    payload: AlertAcknowledgeRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """
    Acknowledge an alert.
    Marks the alert as acknowledged, sets acknowledged_by, logs history,
    and forwards the acknowledgement to LibreNMS if configured.
    """
    query = select(Alert).options(selectinload(Alert.history)).where(Alert.id == alert_id)
    result = await db.execute(query)
    alert = result.scalar_one_or_none()

    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert with ID {alert_id} not found",
        )

    now = datetime.now(timezone.utc)
    alert.status = "acknowledged"
    alert.acknowledged_at = now
    alert.acknowledged_by_id = current_user.id

    comment = payload.comment or f"Acknowledged by {current_user.full_name or current_user.email}"
    history_entry = AlertHistory(
        alert_id=alert.id,
        status="acknowledged",
        message=comment,
        created_at=now,
    )
    db.add(history_entry)
    await db.flush()

    # Forward ACK to LibreNMS
    try:
        client = LibreNMSClient()
        await client.acknowledge_alert(alert.librenms_alert_id, message=comment)
    except Exception:
        pass  # Non-fatal if LibreNMS is offline or mocked

    # Reload alert with relationships eager loaded for response serialization
    reloaded = await db.execute(
        select(Alert).options(selectinload(Alert.history)).where(Alert.id == alert.id)
    )
    return reloaded.scalar_one()
