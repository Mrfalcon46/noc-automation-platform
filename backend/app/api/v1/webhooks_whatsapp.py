"""
Official Meta WhatsApp Cloud API Inbound Webhook Endpoint.

Adheres strictly to Meta's architecture rules:
  - GET: hub.challenge handshake verification
  - POST: Cryptographic HMAC-SHA256 signature verification
  - 3-Second Rule: Instantly enqueues task to Celery and returns HTTP 200 in < 50ms
"""

import hashlib
import hmac
import secrets as crypto_secrets
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger("api.webhooks_whatsapp")
router = APIRouter()


@router.get("/whatsapp", response_class=PlainTextResponse)
async def verify_meta_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
):
    """
    Handle Meta's initial Webhook handshake verification challenge.
    """
    settings = get_settings()
    expected_token = settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN

    if not expected_token:
        logger.error("WHATSAPP_WEBHOOK_VERIFY_TOKEN is not configured on the server")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook verify token not configured",
        )

    if hub_mode == "subscribe" and hub_verify_token and crypto_secrets.compare_digest(hub_verify_token, expected_token):
        logger.info("Meta Webhook verification handshake successful!")
        return PlainTextResponse(content=hub_challenge or "", status_code=200)

    logger.warning("Meta Webhook verification failed: verify_token mismatch or invalid mode")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification token mismatch")


@router.post("/whatsapp")
async def receive_meta_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(None, alias="X-Hub-Signature-256"),
) -> dict[str, Any]:
    """
    Receive and asynchronously ingest inbound Meta WhatsApp Cloud API events.
    Enforces the 3-second rule by returning HTTP 200 OK immediately and delegating
    all database transactions, LibreNMS sync, and outbound messages to Celery.
    """
    settings = get_settings()
    raw_body = await request.body()

    # 1. Cryptographic HMAC verification (MANDATORY when webhook is live — C-7)
    if not settings.WHATSAPP_APP_SECRET:
        logger.error("WHATSAPP_APP_SECRET is not configured — cannot verify webhook signatures")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook signature verification not configured",
        )

    if not x_hub_signature_256 or not x_hub_signature_256.startswith("sha256="):
        logger.warning("Missing or invalid X-Hub-Signature-256 header")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing signature")

    expected_sig = "sha256=" + hmac.new(
        key=settings.WHATSAPP_APP_SECRET.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not crypto_secrets.compare_digest(x_hub_signature_256, expected_sig):
        logger.warning("X-Hub-Signature-256 signature verification failed")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        payload = await request.json()
    except Exception as exc:
        logger.warning(f"Malformed JSON payload from Meta: {exc}")
        return {"status": "ignored", "reason": "Invalid JSON"}

    # 2. Delegate to Celery worker immediately (sub-50ms execution)
    from app.tasks.whatsapp_tasks import process_whatsapp_cloud_webhook
    process_whatsapp_cloud_webhook.delay(payload)

    return {"status": "received"}
