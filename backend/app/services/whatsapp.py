"""
Evolution API WhatsApp Client — Dedicated Self-Hosted Gateway.

Connects to the local Evolution API container to:
  - Send formatted incident alerts to assigned engineers
  - Fetch QR code & connection state for instant Web UI pairing
  - Provide sync (Celery) and async (FastAPI) message dispatching
"""

import re
from typing import Any

import httpx

from app.config import get_settings
from app.core.logging import get_logger
from app.models.alert import Alert
from app.models.device import Device
from app.models.ticket import Ticket

logger = get_logger("whatsapp.evolution")


def clean_phone_number(phone: str) -> str:
    """Normalize phone number to E.164 digits without symbols (e.g. '15551234567')."""
    digits = re.sub(r"\D", "", phone)
    return digits


class EvolutionAPIClient:
    """HTTP Client for the Evolution WhatsApp API Gateway."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        instance_name: str | None = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.EVOLUTION_API_URL).rstrip("/")
        self.api_key = api_key or settings.EVOLUTION_API_KEY
        self.instance = instance_name or settings.EVOLUTION_INSTANCE_NAME
        self.headers = {
            "apikey": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "NOC-Automation-Platform/1.0",
        }

    @staticmethod
    def format_ticket_message(
        ticket: Ticket,
        alert: Alert | None = None,
        device: Device | None = None,
        engineer_name: str | None = None,
    ) -> str:
        """Construct structured WhatsApp Markdown notification message."""
        priority_icon = "🔴" if ticket.priority == "P1" else ("🟠" if ticket.priority == "P2" else "🟡")
        device_str = f"{device.hostname} ({device.ip_address})" if device else "Network Infrastructure"
        rule_str = alert.rule_name if alert else ticket.title

        return f"""{priority_icon} *NOC INCIDENT ALERT* {priority_icon}

🎫 *Ticket:* {ticket.ticket_number}
⚡ *Priority:* {ticket.priority}
📍 *Device:* {device_str}
⚠️ *Incident:* {rule_str}
📝 *Description:* {ticket.description or 'No details provided'}
👨‍💻 *Assigned To:* {engineer_name or 'Unassigned'}
🕒 *Created:* {ticket.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}

----------------------------------------
*Reply with an action:*
👉 *ACK {ticket.ticket_number}* — Acknowledge & take ownership
👉 *PROG {ticket.ticket_number}* — Mark investigation In-Progress
👉 *RESOLVE {ticket.ticket_number}* — Mark incident Resolved
"""

    # ── Async Methods (FastAPI path) ─────────────────────────────
    async def send_text(self, phone: str, message: str) -> dict[str, Any]:
        """Send plain text or markdown message via Evolution API."""
        if not self.base_url or not self.api_key:
            logger.warning("Evolution API not configured, skipping WhatsApp dispatch")
            return {"status": "skipped", "message": "Evolution API not configured"}

        clean_number = clean_phone_number(phone)
        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": clean_number,
            "text": message,
            "options": {
                "delay": 1200,
                "presence": "composing",
                "linkPreview": False,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, headers=self.headers, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.error(f"Failed to send WhatsApp message to {phone}: {exc}")
            raise

    async def get_connection_status(self) -> dict[str, Any]:
        """Check instance connection state (open, connecting, close)."""
        if not self.base_url or not self.api_key:
            return {"state": "disconnected", "instance": self.instance}

        url = f"{self.base_url}/instance/connectionState/{self.instance}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url, headers=self.headers)
                if response.status_code == 404:
                    return {"state": "not_created", "instance": self.instance}
                response.raise_for_status()
                data = response.json()
                # Returns {"instance": {"instanceName": "...", "state": "open"}}
                instance_info = data.get("instance", {})
                return {"state": instance_info.get("state", "disconnected"), "instance": self.instance}
        except Exception as exc:
            logger.warning(f"Error checking Evolution API state: {exc}")
            return {"state": "error", "error": str(exc), "instance": self.instance}

    async def get_qr_code(self) -> dict[str, Any]:
        """Retrieve QR code string/base64 to pair WhatsApp session."""
        if not self.base_url or not self.api_key:
            return {"status": "error", "message": "Evolution API not configured"}

        url = f"{self.base_url}/instance/connect/{self.instance}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=self.headers)
                if response.status_code == 404:
                    # Auto-provision instance if it does not exist yet
                    create_url = f"{self.base_url}/instance/create"
                    create_resp = await client.post(
                        create_url,
                        headers=self.headers,
                        json={"instanceName": self.instance, "qrcode": True, "integration": "WHATSAPP-BAILEYS"},
                    )
                    if create_resp.status_code in (200, 201):
                        data = create_resp.json()
                    else:
                        response = await client.get(url, headers=self.headers)
                        response.raise_for_status()
                        data = response.json()
                else:
                    response.raise_for_status()
                    data = response.json()

                # Normalize base64 image data
                raw_base64 = data.get("base64") or (data.get("qrcode", {}) if isinstance(data.get("qrcode"), dict) else {}).get("base64")
                pairing_code = data.get("pairingCode") or data.get("code")

                if raw_base64 and not raw_base64.startswith("data:image/"):
                    raw_base64 = f"data:image/png;base64,{raw_base64}"

                return {
                    "status": "success",
                    "base64": raw_base64,
                    "pairingCode": pairing_code,
                    "code": data.get("code") or pairing_code,
                    "raw": data,
                }
        except Exception as exc:
            logger.error(f"Failed retrieving QR code: {exc}")
            return {"status": "error", "error": str(exc)}

    # ── Sync Methods (Celery Prefork Worker path) ────────────────
    def sync_send_text(self, phone: str, message: str) -> dict[str, Any]:
        """Synchronous message dispatch for Celery background tasks."""
        if not self.base_url or not self.api_key:
            logger.warning("Evolution API not configured, skipping WhatsApp dispatch")
            return {"status": "skipped", "message": "Evolution API not configured"}

        clean_number = clean_phone_number(phone)
        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": clean_number,
            "text": message,
            "options": {
                "delay": 1000,
                "presence": "composing",
                "linkPreview": False,
            },
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, headers=self.headers, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.error(f"Failed to send WhatsApp message (sync) to {phone}: {exc}")
            raise
