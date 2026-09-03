"""
Notification Channel Endpoints (SMTP Email).

  GET  /api/v1/notifications/status     → Notification service & SMTP status
  POST /api/v1/notifications/test       → Dispatch test email alert
  POST /api/v1/notifications/send-ticket → Manually dispatch incident email alert
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_role
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.models.user import User, UserRole
from app.services.email_service import EmailService

logger = get_logger("api.notifications")
router = APIRouter()


class TestNotificationRequest(BaseModel):
    email: str
    message: str = "Test incident notification from NOC Automation Platform."


class DispatchTicketNotificationRequest(BaseModel):
    ticket_id: int
    recipient_email: str | None = None
    engineer_id: int | None = None


@router.get("/status")
async def get_notification_status(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Check notification channels configuration status (Admin only)."""
    email_service = EmailService()
    return {
        "channels": {
            "email": {
                "configured": email_service.is_configured,
                "host": email_service.settings.SMTP_HOST or None,
                "port": email_service.settings.SMTP_PORT,
                "from_email": email_service.settings.SMTP_FROM_EMAIL,
                "tls": email_service.settings.SMTP_USE_TLS,
            },
            "whatsapp": {
                "status": "decommissioned",
                "message": "WhatsApp integration undergoing architectural replan.",
            },
        },
    }


@router.post("/test")
async def send_test_notification(
    payload: TestNotificationRequest,
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Send a test email alert to verify SMTP connectivity (Admin only)."""
    email_service = EmailService()
    ticket = Ticket(
        id=0,
        ticket_number="NOC-TEST-0001",
        title="NOC Test Notification",
        priority="P1",
        description=payload.message,
    )
    engineer = Engineer(name="Test Recipient", email=payload.email)
    res = email_service.sync_send_ticket_email_alert(
        ticket=ticket,
        engineer=engineer,
        reason="Manual Test Dispatch",
    )
    if res.get("status") == "error":
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Email delivery failed: {res.get('error')}",
        )
    return {"status": "success", "result": res}


@router.post("/send-ticket")
async def send_ticket_notification(
    payload: DispatchTicketNotificationRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Manually dispatch an incident email alert for a specific ticket (Admin only)."""
    query = (
        select(Ticket)
        .options(selectinload(Ticket.device), selectinload(Ticket.alert))
        .where(Ticket.id == payload.ticket_id)
    )
    ticket = (await db.execute(query)).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket {payload.ticket_id} not found")

    recipient_email = payload.recipient_email
    engineer_name = "NOC Engineer"

    if payload.engineer_id:
        eng = await db.get(Engineer, payload.engineer_id)
        if eng:
            recipient_email = eng.email
            engineer_name = eng.name

    if not recipient_email:
        raise HTTPException(status_code=400, detail="No recipient email address specified")

    email_service = EmailService()
    engineer = Engineer(name=engineer_name, email=recipient_email)
    res = email_service.sync_send_ticket_email_alert(
        ticket=ticket,
        engineer=engineer,
        reason="Manual Ticket Dispatch",
    )
    return {"status": "success", "result": res}
