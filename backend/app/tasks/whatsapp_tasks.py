"""
Celery Tasks for Meta WhatsApp Cloud API processing — Queue: default.

Handles asynchronous ingestion of Meta webhooks (The 3-Second Rule):
  - Strict Idempotency Guard (prevent duplicate transitions on network re-delivery)
  - Automatic LibreNMS alert acknowledgment & clearing
  - Free-form outbound confirmation text inside the 24-hour service window
"""

import re
from datetime import datetime, timezone
from typing import Any

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketComment
from app.services.librenms import LibreNMSClient
from app.services.meta_whatsapp import MetaWhatsAppClient, clean_whatsapp_number

logger = get_logger("tasks.whatsapp_cloud")


@shared_task(
    name="app.tasks.whatsapp_tasks.process_whatsapp_cloud_webhook",
    queue="default",
)
def process_whatsapp_cloud_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Asynchronously process an inbound event from Meta WhatsApp Cloud API.
    """
    logger.info("Processing Meta WhatsApp Cloud webhook in Celery...")

    try:
        entries = payload.get("entry", [])
        if not entries:
            return {"status": "ignored", "reason": "No entries"}

        changes = entries[0].get("changes", [])
        if not changes:
            return {"status": "ignored", "reason": "No changes"}

        value = changes[0].get("value", {})
        messages = value.get("messages", [])
        if not messages:
            # Status updates (delivered, read) are acknowledged and skipped
            return {"status": "ignored", "reason": "Status update or empty messages"}

        msg_obj = messages[0]
        sender_phone = clean_whatsapp_number(msg_obj.get("from"))
        msg_type = msg_obj.get("type", "")

        action: str | None = None
        target_ticket_id: int | None = None

        # 1. Parse Interactive Quick-Reply Button Click
        if msg_type == "interactive":
            interactive = msg_obj.get("interactive", {})
            button_reply = interactive.get("button_reply", {})
            button_payload = button_reply.get("id", "")

            if button_payload.startswith("btn_ack_"):
                action = "ACK"
                target_ticket_id = int(button_payload.split("btn_ack_")[1])
            elif button_payload.startswith("btn_res_"):
                action = "RESOLVE"
                target_ticket_id = int(button_payload.split("btn_res_")[1])

        # 2. Parse Text Reply (Fuzzy / Pattern Match)
        elif msg_type == "text":
            text_body = msg_obj.get("text", {}).get("body", "").strip()
            num_match = re.search(r"#?(\d+)", text_body)
            if num_match:
                target_ticket_id = int(num_match.group(1))

            text_lower = text_body.lower()
            if any(k in text_lower for k in ("ack", "on it", "taking", "progress", "prog")):
                action = "ACK"
            elif any(k in text_lower for k in ("resolve", "resolved", "fixed", "close", "done")):
                action = "RESOLVE"

        if not action or not target_ticket_id:
            logger.info(f"Ignored message without recognized ticket action: {msg_obj}")
            return {"status": "ignored", "reason": "No actionable command identified"}

        now = datetime.now(timezone.utc)
        meta_client = MetaWhatsAppClient()

        with SessionLocal() as db:
            # Match engineer by phone
            engineer = None
            if sender_phone:
                eng_query = select(Engineer).where(Engineer.is_active.is_(True))
                all_engineers = db.execute(eng_query).scalars().all()
                for eng in all_engineers:
                    if eng.phone and clean_whatsapp_number(eng.phone).endswith(sender_phone[-10:]):
                        engineer = eng
                        break

            eng_name = engineer.name if engineer else "On-Call Engineer"

            # Fetch Target Ticket
            ticket_query = (
                select(Ticket)
                .options(selectinload(Ticket.alert), selectinload(Ticket.device))
                .where(Ticket.id == target_ticket_id)
            )
            ticket = db.execute(ticket_query).scalar_one_or_none()

            if not ticket:
                logger.warning(f"Ticket #{target_ticket_id} not found for WhatsApp action {action}")
                if sender_phone:
                    meta_client.sync_send_text_message(
                        sender_phone,
                        f"⚠️ Ticket #{target_ticket_id} could not be found in the NOC Automation Platform.",
                    )
                return {"status": "error", "error": f"Ticket #{target_ticket_id} not found"}

            # ── Action 1: Acknowledge ────────────────────────────
            if action == "ACK":
                # Idempotency Guard: prevent duplicate state transitions or duplicate comments
                if ticket.status in ("in_progress", "resolved"):
                    logger.info(f"Ticket #{ticket.id} is already in state '{ticket.status}'. Skipping duplicate ACK.")
                    return {"status": "skipped", "reason": f"Ticket already in status {ticket.status}"}

                ticket.status = "in_progress"
                ticket.updated_at = now

                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=f"[WhatsApp Action] Acknowledged via Meta Cloud API by {eng_name}.",
                    is_internal=False,
                    created_at=now,
                )
                db.add(comment)

                # Sync LibreNMS alert clearance if linked
                librenms_ack_result = "N/A"
                if ticket.alert and ticket.alert.librenms_alert_id:
                    try:
                        librenms = LibreNMSClient()
                        librenms.acknowledge_alert(ticket.alert.librenms_alert_id)
                        librenms_ack_result = f"Cleared alert #{ticket.alert.librenms_alert_id}"
                        logger.info(f"Acknowledged LibreNMS alert #{ticket.alert.librenms_alert_id} for Ticket #{ticket.id}")
                    except Exception as lib_exc:
                        librenms_ack_result = f"Sync failed: {lib_exc}"
                        logger.warning(f"Failed acknowledging LibreNMS alert #{ticket.alert.librenms_alert_id}: {lib_exc}")

                db.commit()

                # Send outbound confirmation inside the 24-hour service window
                if sender_phone:
                    confirmation_msg = (
                        f"✅ *Ticket #{ticket.id} ({ticket.ticket_number}) Acknowledged*\n\n"
                        f"Status: *In-Progress*\n"
                        f"Assignee: *{eng_name}*\n"
                        f"LibreNMS: *{librenms_ack_result}*"
                    )
                    meta_client.sync_send_text_message(sender_phone, confirmation_msg)

                return {"status": "success", "action": "ACK", "ticket_id": ticket.id}

            # ── Action 2: Resolve ────────────────────────────────
            elif action == "RESOLVE":
                if ticket.status == "resolved":
                    logger.info(f"Ticket #{ticket.id} is already resolved. Skipping duplicate RESOLVE.")
                    return {"status": "skipped", "reason": "Ticket already resolved"}

                ticket.status = "resolved"
                ticket.resolved_at = now
                ticket.updated_at = now

                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=f"[WhatsApp Action] Marked Resolved via Meta Cloud API by {eng_name}.",
                    is_internal=False,
                    created_at=now,
                )
                db.add(comment)
                db.commit()

                # Send outbound confirmation inside the 24-hour service window
                if sender_phone:
                    confirmation_msg = (
                        f"🔴 *Ticket #{ticket.id} ({ticket.ticket_number}) Resolved*\n\n"
                        f"Status: *Resolved*\n"
                        f"Closed by: *{eng_name}*"
                    )
                    meta_client.sync_send_text_message(sender_phone, confirmation_msg)

                return {"status": "success", "action": "RESOLVE", "ticket_id": ticket.id}

    except Exception as exc:
        logger.error(f"Error processing Meta WhatsApp webhook in Celery: {exc}")
        return {"status": "error", "error": str(exc)}
