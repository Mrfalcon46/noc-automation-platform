"""
Unit tests for Alert Deduplication and State Transition Tracking — Contract C4.
"""

import pytest
from app.core.database import Base
from app.models.alert import Alert, AlertHistory
from app.services.alert_poller import AlertPollerService
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def memory_db():
    """In-memory SQLite database fixture for fast isolated unit testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session
    Base.metadata.drop_all(engine)


def test_alert_deduplication_and_idempotency(memory_db: Session):
    poller = AlertPollerService()

    raw_alert_1 = {
        "id": 999,
        "hostname": "sw-core-01",
        "rule": "BGP Peer Down",
        "severity": "critical",
        "state": 1,
        "msg": "BGP session down with 10.0.0.1",
    }

    # Run 1: Should create 1 new alert and 1 history record
    alerts_1 = poller.process_raw_alerts(memory_db, [raw_alert_1])
    assert len(alerts_1) == 1
    assert alerts_1[0].librenms_alert_id == 999
    assert alerts_1[0].status == "active"
    assert alerts_1[0].severity == "critical"

    # Verify count in DB
    all_alerts = memory_db.execute(select(Alert)).scalars().all()
    assert len(all_alerts) == 1

    history_records = memory_db.execute(select(AlertHistory)).scalars().all()
    assert len(history_records) == 1

    # Run 2: Exact same alert payload — MUST NOT create duplicate record
    alerts_2 = poller.process_raw_alerts(memory_db, [raw_alert_1])
    assert len(alerts_2) == 1

    all_alerts_after = memory_db.execute(select(Alert)).scalars().all()
    assert len(all_alerts_after) == 1  # Still exactly 1


def test_alert_state_transition_and_history_logging(memory_db: Session):
    poller = AlertPollerService()

    raw_active = {
        "id": 888,
        "hostname": "sw-dist-01",
        "rule": "High CPU",
        "severity": "warning",
        "state": 1,  # active
        "msg": "CPU utilization 95%",
    }

    # Step 1: Ingest active alert
    poller.process_raw_alerts(memory_db, [raw_active])
    alert = memory_db.execute(select(Alert).where(Alert.librenms_alert_id == 888)).scalar_one()
    assert alert.status == "active"

    # Step 2: Ingest cleared alert (state = 0)
    raw_cleared = {
        "id": 888,
        "hostname": "sw-dist-01",
        "rule": "High CPU",
        "severity": "warning",
        "state": 0,  # cleared
        "msg": "CPU utilization normal",
    }
    poller.process_raw_alerts(memory_db, [raw_cleared])

    memory_db.refresh(alert)
    assert alert.status == "cleared"
    assert alert.cleared_at is not None

    # Step 3: Verify audit history logs both transitions
    history = memory_db.execute(select(AlertHistory).where(AlertHistory.alert_id == alert.id)).scalars().all()
    assert len(history) == 2
    assert history[0].status == "active"
    assert history[1].status == "cleared"
