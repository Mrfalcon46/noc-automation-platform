"""
WhatsApp Notifications & Evolution API Inbound Webhook Endpoints.

  GET  /api/v1/notifications/status    → Evolution API instance connection status
  GET  /api/v1/notifications/qr-code   → Evolution API QR code for session pairing
  POST /api/v1/notifications/test      → Dispatch test WhatsApp message
  POST /api/v1/notifications/webhook   → Inbound webhook receiver for interactive replies (ACK/PROG/RESOLVE)
"""

import re
import secrets as crypto_secrets
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_role
from app.config import get_settings
from app.core.logging import get_logger
from app.models.alert import AlertHistory
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.models.user import User, UserRole
from app.services.librenms import LibreNMSClient
from app.services.whatsapp import EvolutionAPIClient, clean_phone_number

logger = get_logger("api.notifications")
router = APIRouter()


class TestNotificationRequest(BaseModel):
    phone: str
    message: str


async def verify_webhook_secret(
    x_webhook_secret: Annotated[str, Header()] = "",
) -> None:
    """
    Authenticate inbound Evolution API webhooks (C-5).

    The gateway must include the configured shared secret in the
    `X-Webhook-Secret` header. Constant-time comparison prevents timing attacks.
    """
    settings = get_settings()
    expected = settings.WEBHOOK_SECRET or settings.WHATSAPP_GATEWAY_KEY
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook secret is not configured on the server",
        )
    if not crypto_secrets.compare_digest(x_webhook_secret, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing webhook secret",
        )


class DispatchTicketNotificationRequest(BaseModel):
    ticket_id: int
    recipient_phone: str | None = None
    engineer_id: int | None = None
    custom_note: str | None = None


# ── Status & QR Code Pairing ─────────────────────────────────────
@router.get("/status")
async def get_whatsapp_status(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Check WhatsApp gateway connection state (Admin only)."""
    client = EvolutionAPIClient()
    status_data = await client.get_connection_status()
    return status_data


@router.post("/reset-session")
async def reset_whatsapp_session(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Reset or recreate the WhatsApp instance to unblock stuck sessions (Admin only)."""
    client = EvolutionAPIClient()
    return await client.reset_session()


@router.get("/qr-code")
async def get_whatsapp_qr_code(
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
    phone: str | None = Query(None, description="Optional phone number for numeric pairing code"),
):
    """Retrieve WhatsApp Web pairing QR code or phone pairing code (Admin only)."""
    client = EvolutionAPIClient()
    qr_data = await client.get_qr_code(phone_number=phone)
    return qr_data


@router.post("/test")
async def send_test_notification(
    payload: TestNotificationRequest,
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Send a test WhatsApp message to verify gateway connectivity (Admin only)."""
    client = EvolutionAPIClient()
    try:
        res = await client.send_text(payload.phone, payload.message)
        return {"status": "success", "response": res}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed sending test notification: {exc}",
        )


@router.post("/dispatch-ticket")
async def dispatch_ticket_alert(
    payload: DispatchTicketNotificationRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Manually dispatch a structured WhatsApp incident card to an engineer or phone number (Admin only)."""
    # 1. Fetch ticket
    stmt = (
        select(Ticket)
        .where(Ticket.id == payload.ticket_id)
        .options(selectinload(Ticket.alert), selectinload(Ticket.device))
    )
    ticket = await db.scalar(stmt)
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    # 2. Determine recipient phone
    target_phone = payload.recipient_phone
    engineer_name = None
    if payload.engineer_id:
        engineer = await db.scalar(select(Engineer).where(Engineer.id == payload.engineer_id))
        if engineer:
            target_phone = engineer.phone
            engineer_name = engineer.name

    if not target_phone or not target_phone.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recipient phone number or Engineer selection is required",
        )

    # 3. Format message
    message = EvolutionAPIClient.format_ticket_message(
        ticket=ticket,
        alert=ticket.alert,
        device=ticket.device,
        engineer_name=engineer_name,
    )
    if payload.custom_note and payload.custom_note.strip():
        message += f"\n\n💬 *Admin Note:* {payload.custom_note.strip()}"

    # 4. Dispatch via Evolution API
    client = EvolutionAPIClient()
    try:
        res = await client.send_text(target_phone, message)

        # 5. Add audit comment to ticket
        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=current_user.id,
            comment=f"📱 Manual WhatsApp incident card dispatched to {target_phone}",
            is_internal=True,
        )
        db.add(comment)
        await db.commit()

        return {
            "status": "sent",
            "ticket_number": ticket.ticket_number,
            "recipient": target_phone,
            "response": res,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed dispatching WhatsApp ticket alert: {exc}",
        )


# ── Inbound Webhook Receiver ─────────────────────────────────────
@router.post("/webhook", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_webhook_secret)])
async def process_whatsapp_webhook(
    payload: dict[str, Any],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Handle inbound events from Evolution API.
    Processes replies like `ACK NOC-2026-0001`, `PROG NOC-2026-0001`, `RESOLVE NOC-2026-0001`.
    """
    logger.info("Received Evolution API webhook payload")

    # Extract event data
    event = payload.get("event")
    data = payload.get("data", {})

    # Only process incoming messages (messages.upsert)
    if event and event != "messages.upsert":
        return {"status": "ignored", "reason": f"Unhandled event type: {event}"}

    # Extract sender phone
    key = data.get("key", {})
    from_me = key.get("fromMe", False)
    if from_me:
        return {"status": "ignored", "reason": "Outgoing message"}

    remote_jid = key.get("remoteJid", "")
    sender_phone = clean_phone_number(remote_jid.split("@")[0])

    # Extract text content
    msg_obj = data.get("message", {})
    text_content = (
        msg_obj.get("conversation")
        or msg_obj.get("extendedTextMessage", {}).get("text")
        or data.get("body", "")
    ).strip()

    if not text_content:
        return {"status": "ignored", "reason": "No text content found in message"}

    logger.info(f"Inbound WhatsApp message from {sender_phone}: '{text_content}'")

    # Look up engineer by sender phone
    engineer_res = await db.execute(
        select(Engineer).where(Engineer.phone.like(f"%{sender_phone[-10:]}%"))
    )
    engineer = engineer_res.scalar_one_or_none()
    engineer_name = engineer.name if engineer else f"Engineer (+{sender_phone})"

    # Parse Command Patterns:
    # 1. ACK NOC-YYYY-XXXX or ACK
    # 2. PROG NOC-YYYY-XXXX or PROG
    # 3. RESOLVE NOC-YYYY-XXXX or RESOLVE
    ticket_match = re.search(r"NOC-\d{4}-\d{4}", text_content, re.IGNORECASE)
    upper_text = text_content.upper()

    ticket: Ticket | None = None
    if ticket_match:
        ticket_number = ticket_match.group(0).upper()
        ticket_res = await db.execute(
            select(Ticket)
            .options(selectinload(Ticket.alert))
            .where(Ticket.ticket_number == ticket_number)
        )
        ticket = ticket_res.scalar_one_or_none()
    elif engineer:
        # If no ticket number in text, find latest active ticket assigned to this engineer
        ticket_res = await db.execute(
            select(Ticket)
            .options(selectinload(Ticket.alert))
            .join(Ticket.assignments)
            .where(
                Ticket.status.in_(["open", "assigned", "in_progress"]),
                TicketAssignment.engineer_id == engineer.id,
            )
            .order_by(Ticket.created_at.desc())
        )
        ticket = ticket_res.scalars().first()

    if not ticket:
        logger.warning(f"Could not correlate WhatsApp message '{text_content}' with an active ticket")
        return {"status": "unmatched", "message": "No matching active ticket found"}

    now = datetime.now(timezone.utc)
    action_taken = ""
    reply_msg = ""

    if "ACK" in upper_text:
        ticket.status = "in_progress"
        ticket.updated_at = now
        action_taken = "Acknowledged and moved to In-Progress"

        # Acknowledge linked alert if exists
        if ticket.alert:
            ticket.alert.status = "acknowledged"
            ticket.alert.acknowledged_at = now
            history = AlertHistory(
                alert_id=ticket.alert.id,
                status="acknowledged",
                message=f"Acknowledged via WhatsApp by {engineer_name}",
                created_at=now,
            )
            db.add(history)
            try:
                ln_client = LibreNMSClient()
                await ln_client.acknowledge_alert(
                    ticket.alert.librenms_alert_id,
                    message=f"ACK via WhatsApp by {engineer_name}",
                )
            except Exception:
                pass

        reply_msg = f"✅ *Ticket {ticket.ticket_number} Acknowledged*\nStatus updated to *In-Progress*. Thanks {engineer_name}!"

    elif "PROG" in upper_text or "PROGRESS" in upper_text:
        ticket.status = "in_progress"
        ticket.updated_at = now
        action_taken = "Marked In-Progress"
        reply_msg = f"🔄 *Ticket {ticket.ticket_number} In-Progress*\nInvestigation is underway by {engineer_name}."

    elif "RESOLVE" in upper_text or "FIXED" in upper_text or "CLOSE" in upper_text:
        ticket.status = "resolved"
        ticket.resolved_at = now
        ticket.updated_at = now
        action_taken = "Marked Resolved"
        reply_msg = f"🎉 *Ticket {ticket.ticket_number} Resolved*\nIncident marked resolved by {engineer_name}."

    else:
        # General reply -> add as work note
        action_taken = "Added Work Note"
        reply_msg = f"💬 *Work Note Recorded* on Ticket {ticket.ticket_number}."

    # Record comment audit
    comment = TicketComment(
        ticket_id=ticket.id,
        comment=f"WhatsApp Action from {engineer_name} (+{sender_phone}): {text_content} ({action_taken})",
        is_internal=False,
        created_at=now,
    )
    db.add(comment)
    await db.flush()

    # Send confirmation back to engineer
    if reply_msg and sender_phone:
        try:
            client = EvolutionAPIClient()
            await client.send_text(sender_phone, reply_msg)
        except Exception as exc:
            logger.warning(f"Could not send WhatsApp confirmation reply: {exc}")

    return {
        "status": "success",
        "ticket_number": ticket.ticket_number,
        "action": action_taken,
        "engineer": engineer_name,
    }
