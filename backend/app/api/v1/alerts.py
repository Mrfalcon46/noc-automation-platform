"""
Alerts REST API Endpoints.

  GET  /api/v1/alerts                  → List alerts with filtering and pagination
  GET  /api/v1/alerts/stats/summary    → Summary metrics (counts by severity/status)
  POST /api/v1/alerts/sync             → Trigger immediate LibreNMS alert poll
  POST /api/v1/alerts/webhook/librenms → Instant LibreNMS Alert Transport webhook
  GET  /api/v1/alerts/{alert_id}       → Get single alert with state history
  POST /api/v1/alerts/{alert_id}/ack   → Acknowledge an active alert
"""

import hmac
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.config import get_settings
from app.models.alert import Alert, AlertHistory
from app.models.user import User, UserRole
from app.schemas.alert import (
    AlertAcknowledgeRequest,
    AlertResponse,
)
from app.services.librenms import LibreNMSClient
from app.tasks.alert_tasks import poll_alerts_task

router = APIRouter()


@router.get("/stats/summary")
async def get_alert_summary(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Aggregate alert counts by severity and status for the dashboard (M-13: single query)."""
    row = (
        await db.execute(
            select(
                func.count(Alert.id).label("all_count"),
                func.sum(case((Alert.status == "active", 1), else_=0)).label("active_total"),
                func.sum(
                    case(
                        (and_(Alert.status == "active", Alert.severity == "critical"), 1),
                        else_=0,
                    )
                ).label("critical_active"),
                func.sum(
                    case(
                        (and_(Alert.status == "active", Alert.severity == "warning"), 1),
                        else_=0,
                    )
                ).label("warning_active"),
                func.sum(case((Alert.status == "acknowledged", 1), else_=0)).label("acknowledged"),
                func.sum(case((Alert.status == "cleared", 1), else_=0)).label("cleared"),
            )
        )
    ).one()

    return {
        "active_total": row.active_total or 0,
        "critical_active": row.critical_active or 0,
        "warning_active": row.warning_active or 0,
        "acknowledged": row.acknowledged or 0,
        "cleared": row.cleared or 0,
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


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED)
async def trigger_alert_sync(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Queue an immediate LibreNMS alert poll outside the Beat schedule."""
    task = poll_alerts_task.delay()
    return {"status": "queued", "task_id": task.id}


@router.post("/webhook/librenms", status_code=status.HTTP_202_ACCEPTED)
async def librenms_alert_webhook(
    x_webhook_secret: Annotated[str | None, Header(alias="X-Webhook-Secret")] = None,
    secret: str | None = Query(None, description="Optional webhook secret query parameter"),
):
    """
    Instant webhook receiver for LibreNMS API Alert Transports.
    Verifies LIBRENMS_WEBHOOK_SECRET and immediately queues poll_alerts_task.
    """
    expected_secret = get_settings().LIBRENMS_WEBHOOK_SECRET
    if not expected_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LibreNMS webhook secret is not configured",
        )

    provided_secret = x_webhook_secret or secret or ""
    if not hmac.compare_digest(provided_secret, expected_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook secret",
        )

    task = poll_alerts_task.delay()
    return {"status": "queued", "task_id": task.id}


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
    await db.commit()

    # Forward ACK to LibreNMS (M-9: guard for missing librenms_alert_id)
    if alert.librenms_alert_id:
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
