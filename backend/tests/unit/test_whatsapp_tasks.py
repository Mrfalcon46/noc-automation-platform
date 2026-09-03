"""
Unit tests for Celery task process_whatsapp_cloud_webhook (idempotency, LibreNMS sync, and 24h confirmation).
"""

from unittest.mock import MagicMock, patch

import pytest
from app.core.database import Base
from app.models.alert import Alert
from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.tasks.whatsapp_tasks import process_whatsapp_cloud_webhook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def memory_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session, SessionClass
    Base.metadata.drop_all(engine)


def test_process_whatsapp_cloud_webhook_ack_flow(memory_db):
    session, SessionClass = memory_db

    # Seed engineer, alert, and ticket
    engineer = Engineer(name="Alice Lead", email="alice@noc.local", phone="+919876543210", is_active=True)
    alert = Alert(librenms_alert_id=9876, rule_name="Device Down", severity="critical")
    session.add_all([engineer, alert])
    session.flush()

    ticket = Ticket(
        ticket_number="NOC-2026-0042",
        title="Spine Switch Down",
        priority="P1",
        status="assigned",
        alert_id=alert.id,
    )
    session.add(ticket)
    session.commit()
    tid = ticket.id

    payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "123456",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "messages": [{
                        "from": "919876543210",
                        "id": "wamid.HBgLMTIzNDU=",
                        "type": "interactive",
                        "interactive": {
                            "type": "button_reply",
                            "button_reply": {"id": f"btn_ack_{tid}", "title": "✅ Acknowledge"}
                        }
                    }]
                }
            }]
        }]
    }

    with (
        patch("app.tasks.whatsapp_tasks.SessionLocal", SessionClass),
        patch("app.tasks.whatsapp_tasks.LibreNMSClient") as mock_librenms,
        patch("app.services.meta_whatsapp.MetaWhatsAppClient.sync_send_text_message") as mock_outbound,
    ):
        mock_librenms_instance = MagicMock()
        mock_librenms.return_value = mock_librenms_instance

        # 1. First execution: Transitions to in_progress & clears LibreNMS
        result = process_whatsapp_cloud_webhook(payload)
        assert result["status"] == "success"
        assert result["action"] == "ACK"

        with SessionClass() as check_db:
            refreshed = check_db.get(Ticket, tid)
            assert refreshed.status == "in_progress"
            assert any("Acknowledged via Meta Cloud API" in c.comment for c in refreshed.comments)

        mock_librenms_instance.acknowledge_alert.assert_called_once_with(9876)
        mock_outbound.assert_called_once()

        # 2. Idempotency Test: Duplicate webhook delivery
        dup_result = process_whatsapp_cloud_webhook(payload)
        assert dup_result["status"] == "skipped"
        # LibreNMS acknowledge should NOT be called again
        assert mock_librenms_instance.acknowledge_alert.call_count == 1
