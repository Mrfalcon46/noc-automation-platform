"""
Integration tests for Evolution API inbound webhook and notification status endpoints.
"""

from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment

# Shared secret required by the hardened webhook (C-5). Matches the value set
# in tests/conftest.py before app import.
WEBHOOK_HEADERS = {"X-Webhook-Secret": "test-webhook-secret"}


@pytest.mark.asyncio
async def test_webhook_ack_action_updates_ticket(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
):
    # Seed engineer
    engineer = Engineer(
        name="Alice Support",
        email="alice.sup@noc.local",
        phone="+15551234567",
        tier=1,
        is_active=True,
    )
    test_async_session.add(engineer)
    await test_async_session.flush()

    # Seed ticket
    ticket = Ticket(
        ticket_number="NOC-2026-0099",
        title="Spine Switch BGP Flap",
        priority="P1",
        status="open",
    )
    test_async_session.add(ticket)
    await test_async_session.commit()

    webhook_payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "remoteJid": "15551234567@s.whatsapp.net",
                "fromMe": False,
                "id": "MSG_EVO_111",
            },
            "message": {
                "conversation": "ACK NOC-2026-0099",
            },
        },
    }

    with patch("app.api.v1.notifications.EvolutionAPIClient.send_text", new_callable=AsyncMock) as mock_reply:
        response = await async_client.post("/api/v1/notifications/webhook", json=webhook_payload, headers=WEBHOOK_HEADERS)
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "success"
        assert result["ticket_number"] == "NOC-2026-0099"
        assert "Acknowledged" in result["action"]

        # Verify ticket was updated in database
        await test_async_session.refresh(ticket)
        assert ticket.status == "in_progress"
        mock_reply.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_resolve_action(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
):
    ticket = Ticket(
        ticket_number="NOC-2026-0100",
        title="Core Link Flapping",
        priority="P2",
        status="in_progress",
    )
    test_async_session.add(ticket)
    await test_async_session.commit()

    webhook_payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "remoteJid": "15559876543@s.whatsapp.net",
                "fromMe": False,
                "id": "MSG_EVO_222",
            },
            "message": {
                "extendedTextMessage": {"text": "RESOLVE NOC-2026-0100 (Replaced SFP fiber)"},
            },
        },
    }

    with patch("app.api.v1.notifications.EvolutionAPIClient.send_text", new_callable=AsyncMock) as mock_reply:
        response = await async_client.post("/api/v1/notifications/webhook", json=webhook_payload, headers=WEBHOOK_HEADERS)
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "success"
        assert "Resolved" in result["action"]

        await test_async_session.refresh(ticket)
        assert ticket.status == "resolved"
        assert ticket.resolved_at is not None
        mock_reply.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_implicit_engineer_ticket_lookup(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
):
    engineer = Engineer(
        name="Bob Network",
        email="bob@noc.local",
        phone="+15557778888",
        tier=2,
        is_active=True,
    )
    test_async_session.add(engineer)
    await test_async_session.flush()

    ticket = Ticket(
        ticket_number="NOC-2026-0105",
        title="Power Supply Unit 2 Fault",
        priority="P1",
        status="assigned",
    )
    test_async_session.add(ticket)
    await test_async_session.flush()

    assignment = TicketAssignment(ticket_id=ticket.id, engineer_id=engineer.id)
    test_async_session.add(assignment)
    await test_async_session.commit()

    # Engineer just texts "PROG" without mentioning the ticket number
    webhook_payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "remoteJid": "15557778888@s.whatsapp.net",
                "fromMe": False,
                "id": "MSG_EVO_333",
            },
            "message": {
                "conversation": "PROG Checking PSU replacement in datacenter",
            },
        },
    }

    with patch("app.api.v1.notifications.EvolutionAPIClient.send_text", new_callable=AsyncMock) as mock_reply:
        response = await async_client.post("/api/v1/notifications/webhook", json=webhook_payload, headers=WEBHOOK_HEADERS)
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "success"
        assert result["ticket_number"] == "NOC-2026-0105"
        assert "In-Progress" in result["action"]

        await test_async_session.refresh(ticket)
        assert ticket.status == "in_progress"
        mock_reply.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_ignored_events(async_client: AsyncClient):
    # Test ignored non-message event
    response = await async_client.post(
        "/api/v1/notifications/webhook",
        json={"event": "contacts.update", "data": {}},
        headers=WEBHOOK_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"

    # Test outgoing message fromMe: true
    response = await async_client.post(
        "/api/v1/notifications/webhook",
        json={
            "event": "messages.upsert",
            "data": {
                "key": {"fromMe": True},
                "message": {"conversation": "Hello"},
            },
        },
        headers=WEBHOOK_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"


@pytest.mark.asyncio
async def test_webhook_rejects_missing_secret(async_client: AsyncClient):
    """C-5: unauthenticated webhook calls must be rejected."""
    response = await async_client.post(
        "/api/v1/notifications/webhook",
        json={"event": "messages.upsert", "data": {}},
    )
    assert response.status_code == 401

    # Wrong secret also rejected
    response = await async_client.post(
        "/api/v1/notifications/webhook",
        json={"event": "messages.upsert", "data": {}},
        headers={"X-Webhook-Secret": "wrong-secret"},
    )
    assert response.status_code == 401
