"""
Ticket Lifecycle & Incident Management Service — Contract C8.

Provides end-to-end management for NOC incident tickets:
  - Atomic ticket creation from LibreNMS alerts
  - Automated ticket number generation (NOC-YYYY-XXXX)
  - Engineer assignment and reassignment audit logging
  - Status workflow transitions (open -> assigned -> in_progress -> resolved -> closed)
  - Ticket comments and work notes
"""

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.alert import Alert
from app.models.device import Device
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.services.engineer_assignment import EngineerAssignmentEngine

logger = get_logger("ticket_service")


class TicketService:
    """Service handling incident ticket lifecycles and workflows."""

    def __init__(self, assignment_engine: EngineerAssignmentEngine | None = None):
        self.assignment_engine = assignment_engine or EngineerAssignmentEngine()

    @staticmethod
    def generate_ticket_number(db: Session, bump: int = 0) -> str:
        """Generate a sequential formatted ticket number (e.g. NOC-2026-0001)."""
        year = datetime.now(timezone.utc).year
        prefix = f"NOC-{year}-"

        # Count existing tickets for this year to generate sequence
        count = db.scalar(
            select(func.count(Ticket.id)).where(Ticket.ticket_number.like(f"{prefix}%"))
        ) or 0

        sequence = count + 1 + bump
        return f"{prefix}{sequence:04d}"

    def create_ticket_from_alert(self, db: Session, alert: Alert) -> Ticket:
        """
        Atomically create a ticket from an active LibreNMS alert.
        Guarantees idempotency — if a ticket already exists for the alert, it is returned.
        """
        existing = db.execute(
            select(Ticket).where(Ticket.alert_id == alert.id)
        ).scalar_one_or_none()
        if existing:
            return existing

        # Fetch device if linked
        device = db.execute(
            select(Device).where(Device.id == alert.device_id)
        ).scalar_one_or_none() if alert.device_id else None

        # Priority mapping
        if alert.severity == "critical":
            priority = "P1"
        elif alert.severity == "warning":
            priority = "P2"
        else:
            priority = "P3"

        ticket_number = self.generate_ticket_number(db)
        now = datetime.now(timezone.utc)

        # Run automated assignment engine
        engineer, reason = self.assignment_engine.find_assignee(db, alert=alert, device=device)
        initial_status = "assigned" if engineer else "open"

        # Allocate a unique number with retry (M-3): ticket_number is UNIQUE in the DB
        ticket: Ticket | None = None
        last_error: Exception | None = None
        for attempt in range(5):
            ticket_number = self.generate_ticket_number(db, bump=attempt)
            ticket = Ticket(
                ticket_number=ticket_number,
                title=f"[{alert.severity.upper()}] {alert.rule_name} on {device.hostname if device else 'Network'}",
                description=alert.message or f"Triggered by alert rule {alert.rule_name}",
                priority=priority,
                status=initial_status,
                notification_status="pending",
                alert_id=alert.id,
                device_id=alert.device_id,
                created_at=now,
                updated_at=now,
            )
            db.add(ticket)
            try:
                db.flush()  # Generate ticket.id
                break
            except IntegrityError as exc:
                last_error = exc
                db.rollback()
                ticket = None

        if ticket is None:
            raise RuntimeError(f"Unable to allocate a unique ticket number: {last_error}")

        # Record assignment if assigned
        if engineer:
            assignment = TicketAssignment(
                ticket_id=ticket.id,
                engineer_id=engineer.id,
                assignment_reason=reason,
                assigned_at=now,
            )
            db.add(assignment)

        # Initial automated comment
        comment = TicketComment(
            ticket_id=ticket.id,
            comment=f"Ticket automatically generated from LibreNMS alert #{alert.librenms_alert_id}. {reason}.",
            is_internal=True,
            created_at=now,
        )
        db.add(comment)
        db.commit()

        # Dispatch WhatsApp notification if assigned (skipped for in-memory unit test databases)
        is_memory_db = db.bind and ":memory:" in str(db.bind.url)
        if not is_memory_db and engineer and engineer.phone:
            try:
                from app.tasks.notification_tasks import dispatch_ticket_whatsapp_notification
                dispatch_ticket_whatsapp_notification.delay(ticket.id)
            except Exception as notify_exc:
                logger.warning(f"Could not enqueue WhatsApp alert for ticket {ticket.id}: {notify_exc}")

        logger.info(f"Created ticket {ticket.ticket_number} (ID: {ticket.id}) assigned to {engineer.name if engineer else 'Unassigned'}")
        return ticket

    def create_manual_ticket(
        self,
        db: Session,
        title: str,
        description: str | None = None,
        priority: str = "P2",
        device_id: int | None = None,
        created_by_id: int | None = None,
        engineer_id: int | None = None,
    ) -> Ticket:
        """Create an incident ticket manually from the UI or CLI."""
        ticket_number = self.generate_ticket_number(db)
        now = datetime.now(timezone.utc)

        # Determine engineer: either manually specified or through assignment engine
        assigned_engineer = None
        reason = "Manual Dispatch"

        if engineer_id:
            assigned_engineer = db.execute(
                select(Engineer).where(Engineer.id == engineer_id, Engineer.is_active.is_(True))
            ).scalar_one_or_none()
        else:
            device = db.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none() if device_id else None
            assigned_engineer, reason = self.assignment_engine.find_assignee(db, device=device)

        status_val = "assigned" if assigned_engineer else "open"

        ticket = Ticket(
            ticket_number=ticket_number,
            title=title,
            description=description,
            priority=priority,
            status=status_val,
            notification_status="pending",
            device_id=device_id,
            created_by_id=created_by_id,
            created_at=now,
            updated_at=now,
        )
        db.add(ticket)
        db.flush()

        if assigned_engineer:
            assignment = TicketAssignment(
                ticket_id=ticket.id,
                engineer_id=assigned_engineer.id,
                assigned_by_id=created_by_id,
                assignment_reason=reason,
                assigned_at=now,
            )
            db.add(assignment)

        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=created_by_id,
            comment=f"Ticket created. Assignee: {assigned_engineer.name if assigned_engineer else 'Unassigned'}.",
            is_internal=False,
            created_at=now,
        )
        db.add(comment)
        db.commit()

        # Dispatch WhatsApp notification if assigned (skipped for in-memory unit test databases)
        is_memory_db = db.bind and ":memory:" in str(db.bind.url)
        if not is_memory_db and assigned_engineer and assigned_engineer.phone:
            try:
                from app.tasks.notification_tasks import dispatch_ticket_whatsapp_notification
                dispatch_ticket_whatsapp_notification.delay(ticket.id)
            except Exception as notify_exc:
                logger.warning(f"Could not enqueue WhatsApp alert for ticket {ticket.id}: {notify_exc}")

        return ticket

    def update_status(
        self,
        db: Session,
        ticket: Ticket,
        new_status: str,
        user_id: int | None = None,
        comment_text: str | None = None,
    ) -> Ticket:
        """Update ticket lifecycle status with audit logging."""
        now = datetime.now(timezone.utc)
        old_status = ticket.status
        ticket.status = new_status
        ticket.updated_at = now

        if new_status == "resolved" and not ticket.resolved_at:
            ticket.resolved_at = now
        elif new_status == "closed" and not ticket.closed_at:
            ticket.closed_at = now

        audit_msg = f"Status changed from '{old_status}' to '{new_status}'"
        if comment_text:
            audit_msg += f": {comment_text}"

        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=user_id,
            comment=audit_msg,
            is_internal=False,
            created_at=now,
        )
        db.add(comment)
        db.commit()
        db.refresh(ticket)
        return ticket

    def assign_ticket(
        self,
        db: Session,
        ticket: Ticket,
        engineer_id: int,
        assigned_by_id: int | None = None,
        reason: str | None = None,
    ) -> Ticket:
        """Assign or reassign an engineer to a ticket."""
        now = datetime.now(timezone.utc)
        engineer = db.execute(
            select(Engineer).where(Engineer.id == engineer_id)
        ).scalar_one_or_none()

        if not engineer:
            raise ValueError(f"Engineer with ID {engineer_id} not found")

        assignment = TicketAssignment(
            ticket_id=ticket.id,
            engineer_id=engineer.id,
            assigned_by_id=assigned_by_id,
            assignment_reason=reason or "Manual Reassignment",
            assigned_at=now,
        )
        db.add(assignment)

        if ticket.status == "open":
            ticket.status = "assigned"
        ticket.updated_at = now

        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=assigned_by_id,
            comment=f"Ticket assigned to {engineer.name} (Tier {engineer.tier}). {reason or ''}",
            is_internal=False,
            created_at=now,
        )
        db.add(comment)
        db.commit()
        db.refresh(ticket)
        return ticket

    def add_comment(
        self,
        db: Session,
        ticket_id: int,
        comment_text: str,
        author_id: int | None = None,
        is_internal: bool = False,
    ) -> TicketComment:
        """Add a work note or comment to a ticket."""
        now = datetime.now(timezone.utc)
        comment = TicketComment(
            ticket_id=ticket_id,
            author_id=author_id,
            comment=comment_text,
            is_internal=is_internal,
            created_at=now,
        )
        db.add(comment)

        # Touch updated_at on ticket
        ticket = db.execute(select(Ticket).where(Ticket.id == ticket_id)).scalar_one_or_none()
        if ticket:
            ticket.updated_at = now

        db.commit()
        db.refresh(comment)
        return comment
