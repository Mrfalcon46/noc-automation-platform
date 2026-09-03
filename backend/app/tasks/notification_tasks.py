"""
Celery WhatsApp Notification Tasks — Queue: default (Contract C3).

Dispatches instant incident notifications to assigned engineers via Evolution API
with automatic exponential backoff retries.
"""

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.services.whatsapp import EvolutionAPIClient

logger = get_logger("tasks.notification")


@shared_task(
    name="app.tasks.notification_tasks.dispatch_ticket_whatsapp_notification",
    queue="default",
    bind=True,
    max_retries=3,
)
def dispatch_ticket_whatsapp_notification(self, ticket_id: int) -> dict:
    """
    Asynchronously dispatch incident WhatsApp alert to the assigned engineer.
    Retries up to 3 times with exponential backoff on network failures.
    """
    logger.info(f"Preparing WhatsApp notification dispatch for Ticket ID {ticket_id} (Attempt {self.request.retries + 1})...")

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
            logger.error(f"Ticket ID {ticket_id} not found for WhatsApp notification")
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

        if not engineer or not engineer.phone:
            logger.info(f"Ticket {ticket.ticket_number} has no assigned engineer with a phone number. Triggering email fallback.")
            ticket.notification_status = "failed"
            if engineer and engineer.email:
                from app.models.ticket import TicketComment
                from app.services.email_service import EmailService
                email_res = EmailService().sync_send_ticket_email_alert(
                    ticket=ticket,
                    engineer=engineer,
                    reason="Assigned engineer has no mobile phone number configured",
                )
                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=f"[Notification Fallback] No phone number for {engineer.name}; sent email alert to {engineer.email} (status: {email_res.get('status')}).",
                    is_internal=True,
                )
                db.add(comment)
            db.commit()
            return {"status": "fallback_email", "reason": "No engineer phone number"}

        client = EvolutionAPIClient()
        message_text = client.format_ticket_message(
            ticket=ticket,
            alert=ticket.alert,
            device=ticket.device,
            engineer_name=engineer.name,
        )

        try:
            res = client.sync_send_text(phone=engineer.phone, message=message_text)
            ticket.notification_status = "sent"
            db.commit()
            logger.info(f"WhatsApp alert sent successfully to {engineer.name} ({engineer.phone}) for Ticket {ticket.ticket_number}")
            return {"status": "sent", "recipient": engineer.phone, "response": res}

        except Exception as exc:
            logger.warning(f"Error dispatching WhatsApp alert to {engineer.phone}: {exc}")
            if self.request.retries < self.max_retries:
                countdown = 15 * (2 ** self.request.retries)  # 15s, 30s, 60s
                logger.info(f"Scheduling retry in {countdown} seconds...")
                raise self.retry(exc=exc, countdown=countdown)
            else:
                logger.error(f"Max retries reached. WhatsApp notification failed for Ticket {ticket.ticket_number}. Triggering email fallback.")
                ticket.notification_status = "failed"

                # Trigger Email Fallback
                from app.models.ticket import TicketComment
                from app.services.email_service import EmailService
                email_service = EmailService()
                email_res = email_service.sync_send_ticket_email_alert(
                    ticket=ticket,
                    engineer=engineer,
                    reason=f"WhatsApp delivery failed: {exc}",
                )

                comment = TicketComment(
                    ticket_id=ticket.id,
                    comment=(
                        f"[Notification Fallback] WhatsApp alert delivery to {engineer.name} ({engineer.phone}) "
                        f"failed: {exc}. Dispatched email alert to {engineer.email} (status: {email_res.get('status')})."
                    ),
                    is_internal=True,
                )
                db.add(comment)
                db.commit()
                return {"status": "failed", "error": str(exc), "email_fallback": email_res}
