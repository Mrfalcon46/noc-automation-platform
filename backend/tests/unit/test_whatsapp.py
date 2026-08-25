"""
Unit tests for EvolutionAPIClient message formatting and phone normalization.
"""

from datetime import datetime, timezone

import pytest
import respx
from app.models.alert import Alert
from app.models.device import Device
from app.models.ticket import Ticket
from app.services.whatsapp import EvolutionAPIClient, clean_phone_number


def test_clean_phone_number():
    assert clean_phone_number("+1 (555) 123-4567") == "15551234567"
    assert clean_phone_number("91-98765-43210") == "919876543210"
    assert clean_phone_number("12345") == "12345"


def test_format_ticket_message():
    client = EvolutionAPIClient()

    device = Device(hostname="sw-core-01", ip_address="10.10.10.1")
    alert = Alert(librenms_alert_id=101, rule_name="BGP Session Down", severity="critical")
    ticket = Ticket(
        ticket_number="NOC-2026-0001",
        title="BGP Session Down on sw-core-01",
        description="Neighbor 192.0.2.1 down",
        priority="P1",
        created_at=datetime(2026, 8, 25, 12, 0, 0, tzinfo=timezone.utc),
    )

    msg = client.format_ticket_message(
        ticket=ticket,
        alert=alert,
        device=device,
        engineer_name="Alice Cisco",
    )

    assert "NOC INCIDENT ALERT" in msg
    assert "NOC-2026-0001" in msg
    assert "P1" in msg
    assert "sw-core-01 (10.10.10.1)" in msg
    assert "BGP Session Down" in msg
    assert "Alice Cisco" in msg
    assert "ACK NOC-2026-0001" in msg


@respx.mock
@pytest.mark.asyncio
async def test_send_text_async_success():
    client = EvolutionAPIClient(
        base_url="http://evolution-api:8080",
        api_key="test-key",
        instance_name="noc-inst",
    )

    mock_route = respx.post("http://evolution-api:8080/message/sendText/noc-inst").respond(
        status_code=200,
        json={"status": "SUCCESS", "message": "Queued"},
    )

    res = await client.send_text("+15551234567", "Test alert")
    assert res["status"] == "SUCCESS"
    assert mock_route.called
