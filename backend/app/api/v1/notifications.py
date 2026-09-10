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


class TestWhatsAppRequest(BaseModel):
    phone: str
    message: str = "NOC Platform test alert — Meta WhatsApp Cloud API"


class UpdateWhatsAppConfigRequest(BaseModel):
    phone_number_id: str
    business_account_id: str = ""
    api_token: str
    webhook_verify_token: str = "noc_meta_verify_token_2026"
    app_secret: str = ""
    template_name: str = "noc_incident_alert"
    template_lang: str = "en_US"
    enabled: bool = True


@router.get("/status")
async def get_notification_status(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Check notification channels configuration status (Admin only)."""
    from app.config import get_settings
    get_settings.cache_clear()

    email_service = EmailService()
    from app.services.meta_whatsapp import MetaWhatsAppClient
    meta_client = MetaWhatsAppClient()
    settings = meta_client.settings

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
                "configured": meta_client.is_configured,
                "enabled": settings.WHATSAPP_CLOUD_ENABLED,
                "phone_number_id": settings.WHATSAPP_PHONE_NUMBER_ID or None,
                "template_name": settings.WHATSAPP_TEMPLATE_NAME,
                "template_lang": settings.WHATSAPP_TEMPLATE_LANG,
                "webhook_path": "/api/v1/webhooks/whatsapp",
                "verify_token": settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN,
            },
        },
    }


@router.put("/whatsapp")
async def update_whatsapp_config(
    payload: UpdateWhatsAppConfigRequest,
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Update runtime Meta WhatsApp Cloud API credentials (Admin only)."""
    import os
    from app.config import get_settings

    if payload.phone_number_id:
        os.environ["WHATSAPP_PHONE_NUMBER_ID"] = payload.phone_number_id.strip()
    if payload.api_token:
        os.environ["WHATSAPP_API_TOKEN"] = payload.api_token.strip()
    if payload.business_account_id:
        os.environ["WHATSAPP_BUSINESS_ACCOUNT_ID"] = payload.business_account_id.strip()
    if payload.webhook_verify_token:
        os.environ["WHATSAPP_WEBHOOK_VERIFY_TOKEN"] = payload.webhook_verify_token.strip()
    if payload.app_secret:
        os.environ["WHATSAPP_APP_SECRET"] = payload.app_secret.strip()
    if payload.template_name:
        os.environ["WHATSAPP_TEMPLATE_NAME"] = payload.template_name.strip()
    if payload.template_lang:
        os.environ["WHATSAPP_TEMPLATE_LANG"] = payload.template_lang.strip()
    os.environ["WHATSAPP_CLOUD_ENABLED"] = "true" if payload.enabled else "false"

    get_settings.cache_clear()
    logger.info("Updated runtime Meta WhatsApp Cloud API settings.")
    return {"status": "success", "message": "WhatsApp Cloud API credentials saved successfully"}


@router.post("/test-whatsapp")
async def send_test_whatsapp(
    payload: TestWhatsAppRequest,
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Send a test WhatsApp message to verify Meta Graph API connectivity (Admin only)."""
    from app.config import get_settings
    get_settings.cache_clear()

    from app.services.meta_whatsapp import MetaWhatsAppClient
    meta_client = MetaWhatsAppClient()

    if not meta_client.is_configured:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Meta WhatsApp Cloud API is not configured. Set WHATSAPP_CLOUD_ENABLED=true, WHATSAPP_PHONE_NUMBER_ID, and WHATSAPP_API_TOKEN.",
        )

    # First attempt: Send as pre-approved template with dummy ticket #0
    dummy_ticket = Ticket(
        id=0,
        ticket_number="NOC-TEST-0001",
        title="Test Incident Verification",
        priority="P1",
    )
    dummy_engineer = Engineer(name="Test Recipient", phone=payload.phone)
    res = meta_client.sync_send_incident_template(dummy_ticket, dummy_engineer)

    # If template fails due to non-existent template in test account, fall back to direct text
    if res.get("status") != "sent":
        res_text = meta_client.sync_send_text_message(payload.phone, payload.message)
        if res_text.get("status") == "sent":
            return {"status": "success", "mode": "text", "result": res_text}
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Meta WhatsApp delivery failed: {res.get('message') or res_text.get('message')}",
        )

    return {"status": "success", "mode": "template", "result": res}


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
