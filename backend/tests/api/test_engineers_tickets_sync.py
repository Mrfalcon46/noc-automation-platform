import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_engineer_active_tickets_count_lifecycle(async_client: AsyncClient, auth_headers: dict):
    """Verify that assigning, updating, and closing tickets dynamically updates active_tickets_count."""
    # 1. Create engineer
    eng_res = await async_client.post(
        "/api/v1/engineers",
        headers=auth_headers,
        json={
            "name": "Sync Verification Engineer",
            "email": "sync.eng@noc.local",
            "phone": "+19998887777",
            "tier": 2,
            "role": "engineer",
        },
    )
    assert eng_res.status_code == 201
    engineer_id = eng_res.json()["id"]
    assert eng_res.json()["active_tickets_count"] == 0

    # 2. Check roster listing
    roster_res = await async_client.get("/api/v1/engineers", headers=auth_headers)
    assert roster_res.status_code == 200
    eng_in_roster = next(e for e in roster_res.json() if e["id"] == engineer_id)
    assert eng_in_roster["active_tickets_count"] == 0

    # 3. Create ticket assigned to this engineer
    ticket_res = await async_client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={
            "title": "BGP Session Down SW-Sync",
            "priority": "P1",
            "engineer_id": engineer_id,
        },
    )
    assert ticket_res.status_code == 201
    ticket_id = ticket_res.json()["id"]
    assert ticket_res.json()["status"] == "assigned"

    # 4. Check roster: active_tickets_count must now be 1
    roster_res2 = await async_client.get("/api/v1/engineers", headers=auth_headers)
    eng_in_roster2 = next(e for e in roster_res2.json() if e["id"] == engineer_id)
    assert eng_in_roster2["active_tickets_count"] == 1

    # 5. Transition ticket to in_progress
    upd_res = await async_client.put(
        f"/api/v1/tickets/{ticket_id}",
        headers=auth_headers,
        json={"status": "in_progress"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["status"] == "in_progress"

    # 6. Check roster: still 1
    roster_res3 = await async_client.get("/api/v1/engineers", headers=auth_headers)
    eng_in_roster3 = next(e for e in roster_res3.json() if e["id"] == engineer_id)
    assert eng_in_roster3["active_tickets_count"] == 1

    # 7. Close ticket
    close_res = await async_client.put(
        f"/api/v1/tickets/{ticket_id}",
        headers=auth_headers,
        json={"status": "closed"},
    )
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "closed"
    assert close_res.json()["closed_at"] is not None

    # 8. Check roster: active_tickets_count must now be 0
    roster_res4 = await async_client.get("/api/v1/engineers", headers=auth_headers)
    eng_in_roster4 = next(e for e in roster_res4.json() if e["id"] == engineer_id)
    assert eng_in_roster4["active_tickets_count"] == 0
