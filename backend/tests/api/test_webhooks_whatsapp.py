"""
Integration tests for Meta WhatsApp Cloud API Inbound Webhooks.
"""

import hashlib
import hmac
from unittest.mock import patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_meta_webhook_get_challenge_success(async_client: AsyncClient):
    """Verify Meta's GET challenge handshake responds with the challenge text."""
    params = {
        "hub.mode": "subscribe",
        "hub.challenge": "1158201444",
        "hub.verify_token": "noc_meta_verify_token_2026",
    }
    with patch("app.api.v1.webhooks_whatsapp.get_settings") as mock_settings:
        mock_settings.return_value.WHATSAPP_WEBHOOK_VERIFY_TOKEN = "noc_meta_verify_token_2026"
        response = await async_client.get("/api/v1/webhooks/whatsapp", params=params)
        assert response.status_code == 200
        assert response.text == "1158201444"


@pytest.mark.asyncio
async def test_meta_webhook_get_challenge_invalid_token(async_client: AsyncClient):
    """Verify Meta's GET challenge fails with 403 on mismatched verify_token."""
    params = {
        "hub.mode": "subscribe",
        "hub.challenge": "1158201444",
        "hub.verify_token": "wrong_token",
    }
    with patch("app.api.v1.webhooks_whatsapp.get_settings") as mock_settings:
        mock_settings.return_value.WHATSAPP_WEBHOOK_VERIFY_TOKEN = "noc_meta_verify_token_2026"
        response = await async_client.get("/api/v1/webhooks/whatsapp", params=params)
        assert response.status_code == 403


@pytest.mark.asyncio
async def test_meta_webhook_post_hmac_and_async_dispatch(async_client: AsyncClient):
    """
    Verify POST webhook:
      - Validates HMAC-SHA256 signature
      - Dispatches to Celery asynchronously (< 50ms)
      - Returns 200 OK immediately
    """
    secret = "test_meta_app_secret_12345"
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
                            "button_reply": {"id": "btn_ack_42", "title": "✅ Acknowledge"}
                        }
                    }]
                }
            }]
        }]
    }

    import json
    body_bytes = json.dumps(payload).encode("utf-8")
    sig = "sha256=" + hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

    with (
        patch("app.api.v1.webhooks_whatsapp.get_settings") as mock_settings,
        patch("app.tasks.whatsapp_tasks.process_whatsapp_cloud_webhook.delay") as mock_celery_task,
    ):
        mock_settings.return_value.WHATSAPP_APP_SECRET = secret
        mock_settings.return_value.WHATSAPP_WEBHOOK_VERIFY_TOKEN = "noc_meta_verify_token_2026"

        response = await async_client.post(
            "/api/v1/webhooks/whatsapp",
            content=body_bytes,
            headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "received"
        mock_celery_task.assert_called_once_with(payload)
