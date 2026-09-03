"""
Unit tests for Email fallback service and SLA Escalation tasks.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from app.core.database import SessionLocal
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment
from app.services.email_service import EmailService
from app.tasks.escalation_tasks import check_unacknowledged_tickets_escalation


def test_email_service_skipped_when_not_configured():
    service = EmailService()
    engineer = Engineer(name="Test Eng", email="eng@noc.local", phone="123")
    ticket = Ticket(id=1, ticket_number="NOC-2026-0001", title="Test", priority="P1")

    with patch.object(service.settings, "SMTP_HOST", ""):
        res = service.sync_send_ticket_email_alert(ticket, engineer)
        assert res["status"] == "skipped"


def test_email_service_send_success():
    service = EmailService()
    engineer = Engineer(name="Test Eng", email="eng@noc.local", phone="123")
    ticket = Ticket(id=1, ticket_number="NOC-2026-0001", title="Test Incident", priority="P1")

    with patch.object(service.settings, "SMTP_HOST", "smtp.test.local"):
        with patch("smtplib.SMTP") as mock_smtp:
            instance = mock_smtp.return_value.__enter__.return_value
            res = service.sync_send_ticket_email_alert(ticket, engineer)
            assert res["status"] == "sent"
            assert res["recipient"] == "eng@noc.local"
            instance.send_message.assert_called_once()


def test_escalation_task_escalates_breached_p1_ticket():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)

    now = datetime.now(timezone.utc)
    with SessionClass() as db:
        # Create Tier 1 assignee and Tier 2 escalation target
        t1_eng = Engineer(name="T1 Engineer", email="t1@noc.local", phone="+15551112222", tier=1, is_active=True)
        t2_eng = Engineer(name="T2 Engineer", email="t2@noc.local", phone="+15552223333", tier=2, is_active=True)
        db.add_all([t1_eng, t2_eng])
        db.flush()

        # Ticket created 15 minutes ago (breaching 10m threshold)
        ticket = Ticket(
            ticket_number=f"NOC-ESC-{int(now.timestamp())}",
            title="Core BGP Loss",
            priority="P1",
            status="assigned",
            created_at=now - timedelta(minutes=15),
            updated_at=now - timedelta(minutes=15),
        )
        db.add(ticket)
        db.flush()

        db.add(TicketAssignment(ticket_id=ticket.id, engineer_id=t1_eng.id, assigned_at=now - timedelta(minutes=15)))
        db.commit()
        tid = ticket.id
        t2_id = t2_eng.id

    with patch("app.tasks.escalation_tasks.SessionLocal", SessionClass):
        with patch("app.tasks.escalation_tasks.EvolutionAPIClient.sync_send_text", return_value={"status": "sent"}):
            result = check_unacknowledged_tickets_escalation()
            assert result["status"] == "success"
            assert result["escalated_tickets_count"] >= 1

    with SessionClass() as db:
        refreshed_ticket = db.get(Ticket, tid)
        assert refreshed_ticket is not None
        # Latest assignment should now be t2_eng
        latest_assign = max(refreshed_ticket.assignments, key=lambda a: a.assigned_at)
        assert latest_assign.engineer_id == t2_id
        assert "SLA Escalation" in latest_assign.assignment_reason
