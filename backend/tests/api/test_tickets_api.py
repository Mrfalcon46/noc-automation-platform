"""
Integration tests for Tickets REST API endpoints.
"""

import pytest
from app.models.engineer import Engineer
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_ticket_lifecycle_crud_and_comments(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # Seed an engineer
    engineer = Engineer(
        name="Support Engineer 1",
        email="eng1@noc.local",
        phone="+1234567890",
        tier=1,
        is_active=True,
    )
    test_async_session.add(engineer)
    await test_async_session.flush()

    # Step 1: Create a manual ticket
    ticket_payload = {
        "title": "Core Router BGP Flapping",
        "description": "BGP session dropping packets every 10 minutes",
        "priority": "P1",
        "engineer_id": engineer.id,
    }
    response = await async_client.post("/api/v1/tickets", json=ticket_payload, headers=auth_headers)
    assert response.status_code == 201
    ticket_data = response.json()
    assert ticket_data["title"] == "Core Router BGP Flapping"
    assert ticket_data["status"] == "assigned"
    assert ticket_data["ticket_number"].startswith("NOC-")
    ticket_id = ticket_data["id"]

    # Step 2: Add a work note comment
    comment_payload = {
        "comment": "Checked interface CRC counters, clear error rate.",
        "is_internal": False,
    }
    comment_res = await async_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json=comment_payload,
        headers=auth_headers,
    )
    assert comment_res.status_code == 201
    assert comment_res.json()["comment"] == "Checked interface CRC counters, clear error rate."

    # Step 3: Transition ticket status to in_progress then resolved
    update_res = await async_client.put(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": "resolved"},
        headers=auth_headers,
    )
    assert update_res.status_code == 200
    updated_data = update_res.json()
    assert updated_data["status"] == "resolved"
    assert updated_data["resolved_at"] is not None

    # Step 4: Verify ticket summary metrics
    stats_res = await async_client.get("/api/v1/tickets/stats/summary", headers=auth_headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total"] >= 1
    assert stats["resolved"] >= 1
