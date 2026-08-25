"""
Integration tests for Alerts REST API endpoints.
"""

import pytest
from app.models.alert import Alert
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_alert_summary_and_list_endpoints(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # Seed test alerts
    alert_1 = Alert(
        librenms_alert_id=5001,
        rule_name="Interface Gi0/1 Down",
        severity="critical",
        status="active",
        message="Gi0/1 transitioned to down state",
    )
    alert_2 = Alert(
        librenms_alert_id=5002,
        rule_name="High Temperature",
        severity="warning",
        status="active",
        message="Switch sensor 1 temp 65C",
    )
    alert_3 = Alert(
        librenms_alert_id=5003,
        rule_name="Power Supply Fail",
        severity="critical",
        status="cleared",
        message="PSU 2 restored",
    )
    test_async_session.add_all([alert_1, alert_2, alert_3])
    await test_async_session.flush()

    # Test summary stats
    stats_res = await async_client.get("/api/v1/alerts/stats/summary", headers=auth_headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["active_total"] == 2
    assert stats["critical_active"] == 1
    assert stats["warning_active"] == 1
    assert stats["cleared"] == 1

    # Test list alerts with status filter
    list_res = await async_client.get("/api/v1/alerts?status=active", headers=auth_headers)
    assert list_res.status_code == 200
    alerts = list_res.json()
    assert len(alerts) == 2


@pytest.mark.asyncio
async def test_acknowledge_alert_endpoint(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    alert = Alert(
        librenms_alert_id=6001,
        rule_name="BGP Session Reset",
        severity="critical",
        status="active",
        message="BGP neighbor 10.0.0.2 reset",
    )
    test_async_session.add(alert)
    await test_async_session.flush()
    await test_async_session.refresh(alert)

    # Acknowledge the alert
    ack_res = await async_client.post(
        f"/api/v1/alerts/{alert.id}/ack",
        json={"comment": "Investigating with ISP NOC"},
        headers=auth_headers,
    )
    assert ack_res.status_code == 200
    ack_data = ack_res.json()
    assert ack_data["status"] == "acknowledged"
    assert ack_data["acknowledged_at"] is not None
