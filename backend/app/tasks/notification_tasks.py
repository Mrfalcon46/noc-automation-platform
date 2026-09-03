"""
Celery Incident Notification Tasks — Queue: default (Contract C3).

Dispatches instant incident notifications to assigned engineers via:
  1. Official Meta WhatsApp Cloud API (Interactive Message Templates with Quick-Reply buttons)
  2. Automatic Instant Fallback to SMTP Email when WhatsApp is unconfigured, disabled, or fails
"""

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketComment
from app.services.email_service import EmailService
from app.services.meta_whatsapp import MetaWhatsAppClient

logger = get_logger("tasks.notification")


@shared_task(
    name="app.tasks.notification_tasks.dispatch_incident_notification",
    queue="default",
    bind=True,
    max_retries=3,
)
def dispatch_incident_notification(self, ticket_id: int) -> dict:
    """
    Asynchronously dispatch incident alert to the assigned engineer.
    Tries Meta WhatsApp Cloud API first (interactive template); falls back to Email on failure.
    """
    logger.info(f"Preparing incident notification dispatch for Ticket ID {ticket_id} (Attempt {self.request.retries + 1})...")

    with SessionLocal() as db:
        query = (
            select(Ticket)
            .options(
                selectinload(Ticket.assignments),
                selectinload(Ticket.alert),
                selectinload(Ticket.device),
            )
            .where(Ticket.id == ticket_id)
        )
        ticket = db.execute(query).scalar_one_or_none()

        if not ticket:
            logger.error(f"Ticket ID {ticket_id} not found for notification")
            return {"status": "error", "error": "Ticket not found"}

        # Find assigned engineer
        latest_assignment = None
        if ticket.assignments:
            latest_assignment = max(ticket.assignments, key=lambda a: a.assigned_at)

        engineer: Engineer | None = None
        if latest_assignment:
            engineer = db.execute(
                select(Engineer).where(Engineer.id == latest_assignment.engineer_id)
            ).scalar_one_or_none()

        if not engineer:
            logger.info(f"Ticket {ticket.ticket_number} has no assigned engineer. Skipping notification.")
            ticket.notification_status = "skipped"
            db.commit()
            return {"status": "skipped", "reason": "No assigned engineer"}

        meta_client = MetaWhatsAppClient()
        email_service = EmailService()

        # ── Primary Channel: Meta WhatsApp Cloud API ─────────────────
        if meta_client.is_configured and engineer.phone:
            try:
                wa_res = meta_client.sync_send_incident_template(ticket, engineer)
                if wa_res.get("status") == "sent":
                    ticket.notification_status = "sent"
                    comment = TicketComment(
                        ticket_id=ticket.id,
                        comment=(
                            f"[Notification Dispatched] Sent Meta WhatsApp Cloud interactive alert to "
                            f"{engineer.name} ({wa_res.get('recipient')}). Message ID: {wa_res.get('message_id')}."
                        ),
                        is_internal=True,
                    )
                    db.add(comment)
                    db.commit()
                    return {"status": "sent", "channel": "whatsapp_cloud", "result": wa_res}

                # Non-retryable Meta error code (e.g. #131014 template missing, #131048 invalid phone)
                if not wa_res.get("retryable", True):
                    logger.warning(
                        f"Non-retryable Meta error ({wa_res.get('code')}: {wa_res.get('message')}). "
                        f"Triggering immediate email fallback for Ticket {ticket.ticket_number}."
                    )
                    email_res = email_service.sync_send_ticket_email_alert(
                        ticket=ticket,
                        engineer=engineer,
                        reason=f"Meta WhatsApp delivery failed: {wa_res.get('message')}",
                    )
                    ticket.notification_status = "sent" if email_res.get("status") == "sent" else "failed"
                    comment = TicketComment(
                        ticket_id=ticket.id,
                        comment=(
                            f"[Notification Fallback] Meta WhatsApp error ({wa_res.get('message')}). "
                            f"Dispatched fallback email to {engineer.email} (Status: {email_res.get('status')})."
                        ),
                        is_internal=True,
                    )
                    db.add(comment)
                    db.commit()
                    return {"status": ticket.notification_status, "channel": "email_fallback", "result": email_res}

                # Retryable network/5xx failure
                raise RuntimeError(f"Meta WhatsApp Cloud API error: {wa_res.get('message')}")

            except Exception as wa_exc:
                logger.warning(f"Error dispatching Meta WhatsApp alert: {wa_exc}")
                if self.request.retries < self.max_retries:
                    countdown = 15 * (2 ** self.request.retries)
                    raise self.retry(exc=wa_exc, countdown=countdown)

                logger.error(f"Max retries reached for WhatsApp. Falling back to Email for Ticket {ticket.ticket_number}.")
                email_res = email_service.sync_send_ticket_email_alert(
                    ticket=ticket,
                    engineer=engineer,
                    reason=f"WhatsApp retries exhausted: {wa_exc}",
                )
                ticket.notification_status = "sent" if email_res.get("status") == "sent" else "failed"
                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=f"[Notification Fallback] WhatsApp failed after retries. Dispatched fallback email to {engineer.email}.",
                    is_internal=True,
                )
                db.add(comment)
                db.commit()
                return {"status": ticket.notification_status, "channel": "email_fallback", "result": email_res}

        # ── Fallback Channel: SMTP Email ─────────────────────────────
        if engineer.email:
            try:
                email_res = email_service.sync_send_ticket_email_alert(
                    ticket=ticket,
                    engineer=engineer,
                    reason="Incident Auto-Dispatch (Email Channel)",
                )
                if email_res.get("status") == "sent":
                    ticket.notification_status = "sent"
                    comment = TicketComment(
                        ticket_id=ticket.id,
                        comment=f"[Notification Dispatched] Sent incident alert email to {engineer.name} ({engineer.email}).",
                        is_internal=True,
                    )
                    db.add(comment)
                else:
                    ticket.notification_status = "skipped" if email_res.get("status") == "skipped" else "failed"

                db.commit()
                return {"status": ticket.notification_status, "channel": "email", "result": email_res}
            except Exception as em_exc:
                logger.warning(f"Error sending incident notification email: {em_exc}")
                ticket.notification_status = "failed"
                db.commit()
                return {"status": "failed", "error": str(em_exc)}

        ticket.notification_status = "skipped"
        db.commit()
        return {"status": "skipped", "reason": "No phone or email configured for engineer"}


# Backward-compatible alias
@shared_task(
    name="app.tasks.notification_tasks.dispatch_ticket_whatsapp_notification",
    queue="default",
)
def dispatch_ticket_whatsapp_notification(ticket_id: int) -> dict:
    """Redirect legacy task name to dispatch_incident_notification."""
    return dispatch_incident_notification(ticket_id)
