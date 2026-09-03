"""
Celery Incident Notification Tasks — Queue: default (Contract C3).

Dispatches instant incident notifications to assigned engineers via SMTP email
with automatic retries.
"""

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketComment
from app.services.email_service import EmailService

logger = get_logger("tasks.notification")


@shared_task(
    name="app.tasks.notification_tasks.dispatch_incident_notification",
    queue="default",
    bind=True,
    max_retries=3,
)
def dispatch_incident_notification(self, ticket_id: int) -> dict:
    """
    Asynchronously dispatch incident alert to the assigned engineer via Email.
    """
    logger.info(f"Preparing incident notification dispatch for Ticket ID {ticket_id}...")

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

        if not engineer or not engineer.email:
            logger.info(f"Ticket {ticket.ticket_number} has no assigned engineer with an email address. Skipping.")
            ticket.notification_status = "skipped"
            db.commit()
            return {"status": "skipped", "reason": "No engineer email address"}

        email_service = EmailService()
        try:
            res = email_service.sync_send_ticket_email_alert(
                ticket=ticket,
                engineer=engineer,
                reason="Incident Auto-Dispatch",
            )
            if res.get("status") == "sent":
                ticket.notification_status = "sent"
                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=f"[Notification Dispatched] Sent incident alert email to {engineer.name} ({engineer.email}).",
                    is_internal=True,
                )
                db.add(comment)
            else:
                ticket.notification_status = "skipped" if res.get("status") == "skipped" else "failed"

            db.commit()
            logger.info(f"Notification result for Ticket {ticket.ticket_number}: {res}")
            return {"status": ticket.notification_status, "recipient": engineer.email, "response": res}

        except Exception as exc:
            logger.warning(f"Error dispatching notification email to {engineer.email}: {exc}")
            if self.request.retries < self.max_retries:
                countdown = 15 * (2 ** self.request.retries)
                raise self.retry(exc=exc, countdown=countdown)
            else:
                ticket.notification_status = "failed"
                db.commit()
                return {"status": "failed", "error": str(exc)}


# Backward-compatible alias for previous task name
@shared_task(
    name="app.tasks.notification_tasks.dispatch_ticket_whatsapp_notification",
    queue="default",
)
def dispatch_ticket_whatsapp_notification(ticket_id: int) -> dict:
    """Redirect legacy whatsapp notification task to dispatch_incident_notification."""
    return dispatch_incident_notification(ticket_id)
