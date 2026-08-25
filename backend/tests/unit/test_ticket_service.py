"""
Unit tests for TicketService lifecycle, numbering, and status transitions.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.alert import Alert
from app.models.device import Device
from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.services.ticket_service import TicketService


@pytest.fixture
def memory_db():
    """In-memory SQLite database fixture for ticket testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session
    Base.metadata.drop_all(engine)


def test_ticket_number_generation_sequence(memory_db: Session):
    service = TicketService()
    num1 = service.generate_ticket_number(memory_db)
    assert num1.endswith("-0001")

    # Insert a dummy ticket and generate second
    t = Ticket(ticket_number=num1, title="Test", status="open", priority="P2")
    memory_db.add(t)
    memory_db.commit()

    num2 = service.generate_ticket_number(memory_db)
    assert num2.endswith("-0002")


def test_create_ticket_from_alert_lifecycle(memory_db: Session):
    service = TicketService()

    # Seed on-call engineer
    eng = Engineer(name="On-Call Lead", email="lead@noc.local", phone="+1000", tier=2, is_active=True, is_on_call=True)
    device = Device(hostname="sw-core-01", ip_address="10.10.10.1", vendor="cisco_ios")
    memory_db.add_all([eng, device])
    memory_db.flush()

    alert = Alert(
        librenms_alert_id=7777,
        rule_name="BGP Session Down",
        severity="critical",
        status="active",
        device_id=device.id,
        message="BGP neighbor dropped",
    )
    memory_db.add(alert)
    memory_db.commit()

    # Create ticket from alert
    ticket = service.create_ticket_from_alert(memory_db, alert)
    assert ticket.ticket_number.startswith("NOC-")
    assert ticket.priority == "P1"  # Critical -> P1
    assert ticket.status == "assigned"
    assert len(ticket.assignments) == 1
    assert ticket.assignments[0].engineer_id == eng.id

    # Test Idempotency: creating again for same alert returns existing ticket
    duplicate = service.create_ticket_from_alert(memory_db, alert)
    assert duplicate.id == ticket.id

    # Test status transitions
    resolved_ticket = service.update_status(memory_db, ticket, "resolved", comment_text="BGP session re-established")
    assert resolved_ticket.status == "resolved"
    assert resolved_ticket.resolved_at is not None

    # Test adding comment
    comment = service.add_comment(memory_db, ticket.id, "Verified routing table", is_internal=False)
    assert comment.comment == "Verified routing table"
    assert comment.ticket_id == ticket.id
