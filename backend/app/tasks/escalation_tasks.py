"""
Celery SLA Timeout & Escalation Tasks — Queue: default.

Monitors active tickets and automatically escalates unacknowledged P1/P2 incidents
to Tier 2 on-call engineers or backup administrators when the primary assignee fails
to respond within the SLA window.
"""

from datetime import datetime, timedelta, timezone

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.services.email_service import EmailService
from app.services.whatsapp import EvolutionAPIClient

logger = get_logger("tasks.escalation")


@shared_task(
    name="app.tasks.escalation_tasks.check_unacknowledged_tickets_escalation",
    queue="default",
)
def check_unacknowledged_tickets_escalation() -> dict:
    """
    Periodic SLA monitoring task.
    Escalates P1 tickets unacknowledged after 10m, and P2 tickets after 20m.
    """
    logger.info("Running periodic check for unacknowledged tickets (SLA Escalation)...")
    now = datetime.now(timezone.utc)
    p1_cutoff = now - timedelta(minutes=10)
    p2_cutoff = now - timedelta(minutes=20)

    escalated_count = 0

    with SessionLocal() as db:
        # Fetch open or assigned tickets that have not yet been moved to in_progress or resolved
        query = (
            select(Ticket)
            .options(
                selectinload(Ticket.assignments),
                selectinload(Ticket.comments),
                selectinload(Ticket.device),
                selectinload(Ticket.alert),
            )
            .where(Ticket.status.in_(["open", "assigned"]))
        )
        tickets = db.execute(query).scalars().all()

        for ticket in tickets:
            created_at = ticket.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)

            age = now - created_at
            age_minutes = int(age.total_seconds() // 60)

            # Check threshold based on priority
            threshold = 10 if ticket.priority == "P1" else (20 if ticket.priority == "P2" else 60)
            is_breached = (ticket.priority == "P1" and created_at <= p1_cutoff) or (
                ticket.priority == "P2" and created_at <= p2_cutoff
            )

            if not is_breached:
                continue

            # Check if an escalation comment was already recorded in the last 20 minutes to prevent spam
            already_escalated = any(
                "[SLA Escalation Triggered]" in (c.comment or "")
                and (now - (c.created_at.replace(tzinfo=timezone.utc) if c.created_at.tzinfo is None else c.created_at)).total_seconds() < 1200
                for c in ticket.comments
            )
            if already_escalated:
                continue

            logger.warning(
                f"Ticket {ticket.ticket_number} (Priority {ticket.priority}) unacknowledged after {age_minutes}m. Triggering escalation!"
            )

            # Find Tier 2 escalation engineer or backup on-call
            escalation_eng = db.execute(
                select(Engineer)
                .where(
                    Engineer.is_active.is_(True),
                    Engineer.tier >= 2,
                )
                .order_by(Engineer.is_on_call.desc(), Engineer.tier.asc())
            ).scalars().first()

            if not escalation_eng:
                # Fallback to any active engineer with least load
                escalation_eng = db.execute(
                    select(Engineer).where(Engineer.is_active.is_(True)).order_by(Engineer.id.asc())
                ).scalars().first()

            if not escalation_eng:
                logger.error("No active engineer available in system for escalation.")
                continue

            # Reassign ticket
            assignment = TicketAssignment(
                ticket_id=ticket.id,
                engineer_id=escalation_eng.id,
                assignment_reason=f"SLA Escalation ({age_minutes}m unacknowledged breach)",
                assigned_at=now,
            )
            db.add(assignment)
            ticket.status = "assigned"
            ticket.updated_at = now

            comment_text = (
                f"[SLA Escalation Triggered] Ticket #{ticket.id} ({ticket.ticket_number}) remained unacknowledged "
                f"for {age_minutes} minutes (SLA threshold: {threshold}m). Reassigned to {escalation_eng.name} (Tier {escalation_eng.tier})."
            )
            comment = TicketComment(
                ticket_id=ticket.id,
                comment=comment_text,
                is_internal=False,
                created_at=now,
            )
            db.add(comment)
            db.commit()

            # Dispatch Urgent Escalation WhatsApp Alert
            device_str = f"{ticket.device.hostname} ({ticket.device.ip_address})" if ticket.device else "Network Infrastructure"
            escalation_msg = f"""🚨 *SLA ESCALATION NOTICE* 🚨

Incident *#{ticket.id} ({ticket.ticket_number})* has breached the SLA acknowledgement window (> {threshold}m).

⚡ *Priority:* {ticket.priority}
📍 *Device:* {device_str}
⚠️ *Issue:* {ticket.title}
🕒 *Unacknowledged Age:* {age_minutes} minutes
👨‍💻 *Escalated Assignee:* {escalation_eng.name}

----------------------------------------
👉 Reply *ACK {ticket.id}* to take ownership
👉 Reply *RESOLVE {ticket.id}* to close
"""
            if escalation_eng.phone:
                try:
                    client = EvolutionAPIClient()
                    client.sync_send_text(escalation_eng.phone, escalation_msg)
                    logger.info(f"Escalation WhatsApp alert sent to {escalation_eng.name} ({escalation_eng.phone})")
                except Exception as wa_err:
                    logger.warning(f"Could not send escalation WhatsApp to {escalation_eng.phone}: {wa_err}")

            # Also dispatch Email alert to escalation engineer
            if escalation_eng.email:
                try:
                    email_service = EmailService()
                    email_service.sync_send_ticket_email_alert(
                        ticket=ticket,
                        engineer=escalation_eng,
                        reason=f"SLA Escalation: {age_minutes}m unacknowledged breach",
                    )
                except Exception as em_err:
                    logger.warning(f"Could not send escalation email to {escalation_eng.email}: {em_err}")

            escalated_count += 1

    return {"status": "success", "escalated_tickets_count": escalated_count}
