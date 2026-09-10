"""
Integration tests for notifications status and email alert endpoints.
"""

from unittest.mock import patch

import pytest
from app.models.ticket import Ticket
from app.models.user import User
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
def test_admin_headers(test_admin_user: User) -> dict[str, str]:
    from app.core.security import create_access_token
    token = create_access_token(subject=str(test_admin_user.id), role=test_admin_user.role.value)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_get_notification_status(
    async_client: AsyncClient,
    test_admin_headers: dict[str, str],
):
    response = await async_client.get("/api/v1/notifications/status", headers=test_admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "channels" in data
    assert "email" in data["channels"]
    assert "whatsapp" in data["channels"]
    assert "configured" in data["channels"]["whatsapp"]
    assert data["channels"]["whatsapp"]["template_name"] == "noc_incident_alert"


@pytest.mark.asyncio
async def test_send_test_email_notification(
    async_client: AsyncClient,
    test_admin_headers: dict[str, str],
):
    payload = {
        "email": "noc-admin@noc.local",
        "message": "Testing SMTP incident alerting pipeline",
    }
    with patch("app.services.email_service.EmailService.sync_send_ticket_email_alert", return_value={"status": "sent"}):
        response = await async_client.post("/api/v1/notifications/test", json=payload, headers=test_admin_headers)
        assert response.status_code == 200
        assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_send_ticket_email_notification(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    test_admin_headers: dict[str, str],
):
    ticket = Ticket(
        ticket_number="NOC-2026-0999",
        title="Edge Link Down",
        priority="P1",
        status="open",
    )
    test_async_session.add(ticket)
    await test_async_session.commit()

    payload = {"ticket_id": ticket.id, "recipient_email": "engineer-oncall@noc.local"}
    with patch("app.services.email_service.EmailService.sync_send_ticket_email_alert", return_value={"status": "sent"}):
        response = await async_client.post("/api/v1/notifications/send-ticket", json=payload, headers=test_admin_headers)
        assert response.status_code == 200
        assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_update_whatsapp_config(
    async_client: AsyncClient,
    test_admin_headers: dict[str, str],
):
    payload = {
        "phone_number_id": "1336372302895902",
        "api_token": "EAAP2cb7kJKYBSQYde13ZB5VMlRGfxd1IJvRNDQRI533ZCPWZAn1ZAkmH67LhXE3HYhR7g0vNrracPesDrPUDtUeOfilZCDpLfqFkpZBZBauTFzJq1hKqZASfKIiUUR6DXw5EaM6rJFZAnUXZCsIVPkdPr6ZBhhpZC7t9UkZCoTYInZBjEirFKSK5vbP2exlxKE1exUSXGaaTJ4ZCL0EgyBB960q91mh0Hd7p6N90lj5DGlg1CyZACqYsqZBWevCUwnzS1WhDSbtEbZAbgcYAmPK0ECFznKBIJVfpiPE39YBWCK3gZDZD",
        "business_account_id": "2113836992836977",
        "enabled": True,
    }
    response = await async_client.put("/api/v1/notifications/whatsapp", json=payload, headers=test_admin_headers)
    assert response.status_code == 200
    assert response.json()["status"] == "success"

    # Status should now reflect configured WhatsApp
    status_res = await async_client.get("/api/v1/notifications/status", headers=test_admin_headers)
    assert status_res.status_code == 200
    assert status_res.json()["channels"]["whatsapp"]["configured"] is True
    assert status_res.json()["channels"]["whatsapp"]["phone_number_id"] == "1336372302895902"
