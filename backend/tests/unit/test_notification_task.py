"""
Unit tests for Celery incident notification task.
"""

from unittest.mock import MagicMock, patch

import pytest
from app.core.database import Base
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment
from app.tasks.notification_tasks import dispatch_incident_notification
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def memory_db():
    """In-memory SQLite database fixture for notification task testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session, SessionClass
    Base.metadata.drop_all(engine)


def test_dispatch_incident_notification_success(memory_db):
    session, SessionClass = memory_db

    # Seed engineer and ticket
    engineer = Engineer(name="Alice Lead", email="alice@noc.local", phone="+15551234567", is_active=True)
    ticket = Ticket(ticket_number="NOC-2026-0500", title="Switch Fan Failure", priority="P1", status="assigned")
    session.add_all([engineer, ticket])
    session.flush()

    assignment = TicketAssignment(ticket_id=ticket.id, engineer_id=engineer.id)
    session.add(assignment)
    session.commit()

    mock_task = MagicMock()
    mock_task.request.retries = 0

    with (
        patch("app.tasks.notification_tasks.SessionLocal", SessionClass),
        patch("app.services.meta_whatsapp.MetaWhatsAppClient.is_configured", False),
        patch("app.services.email_service.EmailService.sync_send_ticket_email_alert", return_value={"status": "sent"}),
    ):
        result = dispatch_incident_notification.apply(args=[ticket.id]).get()
        assert result["status"] == "sent"
        assert result["channel"] in ("email", "email_fallback")

        # Verify DB ticket status
        with SessionClass() as check_session:
            reloaded = check_session.get(Ticket, ticket.id)
            assert reloaded.notification_status == "sent"


def test_dispatch_incident_notification_whatsapp_success(memory_db):
    session, SessionClass = memory_db

    engineer = Engineer(name="Alice Lead", email="alice@noc.local", phone="+919876543210", is_active=True)
    ticket = Ticket(ticket_number="NOC-2026-0501", title="Core Router Down", priority="P1", status="assigned")
    session.add_all([engineer, ticket])
    session.flush()

    assignment = TicketAssignment(ticket_id=ticket.id, engineer_id=engineer.id)
    session.add(assignment)
    session.commit()

    with (
        patch("app.tasks.notification_tasks.SessionLocal", SessionClass),
        patch("app.services.meta_whatsapp.MetaWhatsAppClient.is_configured", True),
        patch(
            "app.services.meta_whatsapp.MetaWhatsAppClient.sync_send_incident_template",
            return_value={"status": "sent", "recipient": "919876543210", "message_id": "wamid.123"},
        ),
    ):
        result = dispatch_incident_notification.apply(args=[ticket.id]).get()
        assert result["status"] == "sent"
        assert result["channel"] == "whatsapp_cloud"


def test_dispatch_incident_notification_meta_non_retryable_error_falls_back_to_email(memory_db):
    session, SessionClass = memory_db

    engineer = Engineer(name="Alice Lead", email="alice@noc.local", phone="+919876543210", is_active=True)
    ticket = Ticket(ticket_number="NOC-2026-0502", title="Spine Flapping", priority="P1", status="assigned")
    session.add_all([engineer, ticket])
    session.flush()

    assignment = TicketAssignment(ticket_id=ticket.id, engineer_id=engineer.id)
    session.add(assignment)
    session.commit()

    with (
        patch("app.tasks.notification_tasks.SessionLocal", SessionClass),
        patch("app.services.meta_whatsapp.MetaWhatsAppClient.is_configured", True),
        patch(
            "app.services.meta_whatsapp.MetaWhatsAppClient.sync_send_incident_template",
            return_value={"status": "error", "code": 131014, "message": "Template does not exist", "retryable": False},
        ),
        patch(
            "app.services.email_service.EmailService.sync_send_ticket_email_alert",
            return_value={"status": "sent", "recipient": "alice@noc.local"},
        ) as mock_email,
    ):
        result = dispatch_incident_notification.apply(args=[ticket.id]).get()
        assert result["status"] == "sent"
        assert result["channel"] == "email_fallback"
        mock_email.assert_called_once()
