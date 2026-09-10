"""
Notification Channel Endpoints (SMTP Email).

  GET  /api/v1/notifications/status     → Notification service & SMTP status
  POST /api/v1/notifications/test       → Dispatch test email alert
  POST /api/v1/notifications/send-ticket → Manually dispatch incident email alert
"""

from typing import Annotated, Any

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


import os
from app.models.setting import AppSetting
from app.services.meta_whatsapp import MetaWhatsAppClient


async def get_effective_whatsapp_settings(db: AsyncSession) -> dict[str, Any]:
    """Retrieve WhatsApp configuration resolving Database > Environment > .env settings."""
    from app.config import get_settings
    settings = get_settings()

    phone_id_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_PHONE_NUMBER_ID"))
    token_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_API_TOKEN"))
    waba_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_BUSINESS_ACCOUNT_ID"))
    tpl_name_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_TEMPLATE_NAME"))
    tpl_lang_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_TEMPLATE_LANG"))
    verify_token_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "WHATSAPP_WEBHOOK_VERIFY_TOKEN"))

    phone_number_id = (
        (phone_id_setting.value if phone_id_setting and phone_id_setting.value else None)
        or os.environ.get("WHATSAPP_PHONE_NUMBER_ID")
        or settings.WHATSAPP_PHONE_NUMBER_ID
        or ""
    ).strip()

    api_token = (
        (token_setting.value if token_setting and token_setting.value else None)
        or os.environ.get("WHATSAPP_API_TOKEN")
        or settings.WHATSAPP_API_TOKEN
        or ""
    ).strip()

    business_account_id = (
        (waba_setting.value if waba_setting and waba_setting.value else None)
        or os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID")
        or settings.WHATSAPP_BUSINESS_ACCOUNT_ID
        or ""
    ).strip()

    template_name = (
        (tpl_name_setting.value if tpl_name_setting and tpl_name_setting.value else None)
        or os.environ.get("WHATSAPP_TEMPLATE_NAME")
        or settings.WHATSAPP_TEMPLATE_NAME
        or "noc_incident_alert"
    ).strip()

    template_lang = (
        (tpl_lang_setting.value if tpl_lang_setting and tpl_lang_setting.value else None)
        or os.environ.get("WHATSAPP_TEMPLATE_LANG")
        or settings.WHATSAPP_TEMPLATE_LANG
        or "en_US"
    ).strip()

    verify_token = (
        (verify_token_setting.value if verify_token_setting and verify_token_setting.value else None)
        or os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN")
        or settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN
        or "noc_meta_verify_token_2026"
    ).strip()

    is_configured = bool(phone_number_id and api_token)

    return {
        "phone_number_id": phone_number_id,
        "api_token": api_token,
        "business_account_id": business_account_id,
        "template_name": template_name,
        "template_lang": template_lang,
        "verify_token": verify_token,
        "configured": is_configured,
    }


@router.get("/status")
async def get_notification_status(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Check notification channels configuration status (Admin only)."""
    email_service = EmailService()
    wa_settings = await get_effective_whatsapp_settings(db)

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
                "configured": wa_settings["configured"],
                "enabled": wa_settings["configured"],
                "phone_number_id": wa_settings["phone_number_id"] or None,
                "template_name": wa_settings["template_name"],
                "template_lang": wa_settings["template_lang"],
                "webhook_path": "/api/v1/webhooks/whatsapp",
                "verify_token": wa_settings["verify_token"],
            },
        },
    }


@router.put("/whatsapp")
async def update_whatsapp_config(
    payload: UpdateWhatsAppConfigRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Update and persist Meta WhatsApp Cloud API credentials into database (Admin only)."""
    from app.config import get_settings

    # Helper to upsert AppSetting record
    async def _upsert_setting(key: str, val: str, desc: str, is_secret: bool = False):
        s = await db.scalar(select(AppSetting).where(AppSetting.key == key))
        if not s:
            s = AppSetting(key=key, description=desc, is_secret=is_secret)
            db.add(s)
        s.value = val
        s.updated_by_id = current_user.id

    if payload.phone_number_id:
        phone_id = payload.phone_number_id.strip()
        os.environ["WHATSAPP_PHONE_NUMBER_ID"] = phone_id
        await _upsert_setting("WHATSAPP_PHONE_NUMBER_ID", phone_id, "Meta WhatsApp Phone Number ID")

    if payload.api_token:
        token = payload.api_token.strip()
        os.environ["WHATSAPP_API_TOKEN"] = token
        await _upsert_setting("WHATSAPP_API_TOKEN", token, "Meta WhatsApp API Access Token", is_secret=True)

    if payload.business_account_id:
        waba_id = payload.business_account_id.strip()
        os.environ["WHATSAPP_BUSINESS_ACCOUNT_ID"] = waba_id
        await _upsert_setting("WHATSAPP_BUSINESS_ACCOUNT_ID", waba_id, "Meta WhatsApp Business Account ID")

    if payload.webhook_verify_token:
        v_token = payload.webhook_verify_token.strip()
        os.environ["WHATSAPP_WEBHOOK_VERIFY_TOKEN"] = v_token
        await _upsert_setting("WHATSAPP_WEBHOOK_VERIFY_TOKEN", v_token, "WhatsApp Webhook Verify Token")

    if payload.template_name:
        t_name = payload.template_name.strip()
        os.environ["WHATSAPP_TEMPLATE_NAME"] = t_name
        await _upsert_setting("WHATSAPP_TEMPLATE_NAME", t_name, "WhatsApp Incident Alert Template Name")

    if payload.template_lang:
        t_lang = payload.template_lang.strip()
        os.environ["WHATSAPP_TEMPLATE_LANG"] = t_lang
        await _upsert_setting("WHATSAPP_TEMPLATE_LANG", t_lang, "WhatsApp Incident Alert Template Language")

    os.environ["WHATSAPP_CLOUD_ENABLED"] = "true" if payload.enabled else "false"
    await _upsert_setting("WHATSAPP_CLOUD_ENABLED", "true" if payload.enabled else "false", "WhatsApp Cloud API Enabled Flag")

    await db.commit()
    get_settings.cache_clear()

    logger.info("Successfully persisted Meta WhatsApp Cloud API credentials to PostgreSQL.")
    return {"status": "success", "message": "WhatsApp Cloud API credentials saved and activated successfully"}


@router.post("/test-whatsapp")
async def send_test_whatsapp(
    payload: TestWhatsAppRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Send a test WhatsApp message to verify Meta Graph API connectivity (Admin only)."""
    wa_settings = await get_effective_whatsapp_settings(db)

    if not wa_settings["configured"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Meta WhatsApp Cloud API is not configured. Please save your Phone Number ID and Access Token in Settings.",
        )

    meta_client = MetaWhatsAppClient(
        phone_number_id=wa_settings["phone_number_id"],
        api_token=wa_settings["api_token"],
        template_name=wa_settings["template_name"],
        template_lang=wa_settings["template_lang"],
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
