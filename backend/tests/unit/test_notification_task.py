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
        patch("app.services.email_service.EmailService.sync_send_ticket_email_alert", return_value={"status": "sent"}),
    ):
        result = dispatch_incident_notification.apply(args=[ticket.id]).get()
        assert result["status"] == "sent"
        assert result["recipient"] == "alice@noc.local"

        # Verify DB ticket status
        with SessionClass() as check_session:
            reloaded = check_session.get(Ticket, ticket.id)
            assert reloaded.notification_status == "sent"
