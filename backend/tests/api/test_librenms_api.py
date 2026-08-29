"""
Integration tests for LibreNMS Configuration and User Management endpoints.
"""

import pytest
from app.core.security import verify_password
from app.models.engineer import Engineer
from app.models.user import User, UserRole
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_librenms_config_get_and_update(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # 1. Get initial config
    res = await async_client.get("/api/v1/librenms/config", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert "url" in data
    assert "poll_interval_seconds" in data
    assert "sync_interval_seconds" in data

    # 2. Update config
    update_payload = {
        "url": "http://192.168.10.50:8000",
        "token": "test-new-api-token-12345",
        "poll_interval_seconds": 45,
        "sync_interval_seconds": 600,
    }
    update_res = await async_client.put(
        "/api/v1/librenms/config",
        json=update_payload,
        headers=auth_headers,
    )
    assert update_res.status_code == 200

    # 3. Verify changes persisted
    res2 = await async_client.get("/api/v1/librenms/config", headers=auth_headers)
    assert res2.status_code == 200
    updated_data = res2.json()
    assert updated_data["url"] == "http://192.168.10.50:8000"
    assert updated_data["poll_interval_seconds"] == 45
    assert updated_data["sync_interval_seconds"] == 600


@pytest.mark.asyncio
async def test_admin_user_management_and_password_update(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # Create target engineer user
    target_user = User(
        email="engineer.bob@noc.local",
        hashed_password="initial_hashed_pw",
        full_name="Bob Network",
        role=UserRole.ENGINEER,
        is_active=True,
    )
    test_async_session.add(target_user)
    await test_async_session.flush()

    # 1. List users
    users_res = await async_client.get("/api/v1/auth/users", headers=auth_headers)
    assert users_res.status_code == 200
    users = users_res.json()
    assert any(u["email"] == "engineer.bob@noc.local" for u in users)

    # 2. Admin resets Bob's password
    new_pw = "NewSecureP@ssw0rd2026!"
    pw_res = await async_client.put(
        f"/api/v1/auth/users/{target_user.id}/password",
        json={"password": new_pw},
        headers=auth_headers,
    )
    assert pw_res.status_code == 200

    # Verify password hash updated
    updated_user = await test_async_session.scalar(select(User).where(User.id == target_user.id))
    assert verify_password(new_pw, updated_user.hashed_password)


@pytest.mark.asyncio
async def test_engineer_deletion(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    engineer = Engineer(
        name="Charlie Test",
        email="charlie.test@noc.local",
        phone="+15559876543",
        tier=2,
    )
    test_async_session.add(engineer)
    await test_async_session.flush()

    # Delete engineer
    del_res = await async_client.delete(f"/api/v1/engineers/{engineer.id}", headers=auth_headers)
    assert del_res.status_code in (200, 204)

    # Confirm removed
    check = await test_async_session.scalar(select(Engineer).where(Engineer.id == engineer.id))
    assert check is None
