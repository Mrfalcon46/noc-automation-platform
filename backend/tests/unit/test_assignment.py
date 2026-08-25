"""
Unit tests for Multi-Criteria Engineer Assignment Engine.
"""

import pytest
from app.core.database import Base
from app.models.alert import Alert
from app.models.device import Device
from app.models.engineer import AssignmentRule, Engineer, Site
from app.services.engineer_assignment import EngineerAssignmentEngine
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def memory_db():
    """In-memory SQLite database fixture for assignment testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session
    Base.metadata.drop_all(engine)


def test_direct_engineer_rule_matching(memory_db: Session):
    engine = EngineerAssignmentEngine()

    # Seed site and engineers
    site = Site(name="Austin DC", code="AUS-01")
    eng_cisco = Engineer(name="Alice Cisco", email="alice@noc.local", phone="+1555001", tier=2, is_active=True)
    eng_arista = Engineer(name="Bob Arista", email="bob@noc.local", phone="+1555002", tier=2, is_active=True)
    memory_db.add_all([site, eng_cisco, eng_arista])
    memory_db.flush()

    # Rule 1: Arista vendor alerts -> Bob Arista (priority 10)
    rule_arista = AssignmentRule(
        name="Arista Escalation",
        priority=10,
        match_vendor="arista_eos",
        target_engineer_id=eng_arista.id,
        is_active=True,
    )
    # Rule 2: Critical severity alerts -> Alice Cisco (priority 50)
    rule_critical = AssignmentRule(
        name="Critical Alerts Escalation",
        priority=50,
        match_severity="critical",
        target_engineer_id=eng_cisco.id,
        is_active=True,
    )
    memory_db.add_all([rule_arista, rule_critical])
    memory_db.commit()

    # Scenario A: Critical severity on Cisco switch -> Matches Rule 2 (Alice)
    cisco_dev = Device(hostname="sw-core", ip_address="10.0.0.1", vendor="cisco_ios")
    alert_crit = Alert(librenms_alert_id=1, rule_name="Link Down", severity="critical", status="active")
    assignee_a, reason_a = engine.find_assignee(memory_db, alert=alert_crit, device=cisco_dev)
    assert assignee_a.id == eng_cisco.id
    assert "Critical Alerts Escalation" in reason_a

    # Scenario B: Critical severity on Arista switch -> Matches Rule 1 because priority 10 < 50 (Bob)
    arista_dev = Device(hostname="sw-leaf", ip_address="10.0.0.2", vendor="arista_eos")
    assignee_b, reason_b = engine.find_assignee(memory_db, alert=alert_crit, device=arista_dev)
    assert assignee_b.id == eng_arista.id
    assert "Arista Escalation" in reason_b


def test_on_call_fallback_when_no_rules_match(memory_db: Session):
    engine = EngineerAssignmentEngine()

    eng_normal = Engineer(name="Charlie Off-Duty", email="charlie@noc.local", phone="+1555003", tier=1, is_active=True, is_on_call=False)
    eng_on_call = Engineer(name="Dave On-Call", email="dave@noc.local", phone="+1555004", tier=1, is_active=True, is_on_call=True)
    memory_db.add_all([eng_normal, eng_on_call])
    memory_db.commit()

    # An alert with no matching rules should dispatch to the on-call engineer
    alert = Alert(librenms_alert_id=2, rule_name="Generic Notification", severity="warning", status="active")
    assignee, reason = engine.find_assignee(memory_db, alert=alert)

    assert assignee.id == eng_on_call.id
    assert "On-Call" in reason
